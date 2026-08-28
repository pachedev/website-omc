# -*- coding: utf-8 -*-
import json
import logging

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Timeout of a heartbeat call. Short on purpose: an unreachable monitoring
# tool must never hold a scheduler worker.
REQUEST_TIMEOUT = 5

# Every supported tool speaks a slightly different dialect of the same idea:
# "tell me you are alive". Keeping them as data instead of branches means
# adding a tool is one entry here, and swapping tools is a dropdown - the
# health endpoint itself is plain HTTP and belongs to no vendor.
TOOL_PRESETS = {
    "kuma": {
        "label": "Uptime Kuma",
        "method": "get",
        "hint": "Create a monitor of type Push and paste its Push URL.",
    },
    "healthchecks": {
        "label": "Healthchecks.io",
        "method": "get",
        "hint": "Paste the ping URL of the check. Failures are reported on /fail.",
    },
    "betterstack": {
        "label": "Better Stack",
        "method": "get",
        "hint": "Paste the heartbeat URL. Failures are reported on /fail.",
    },
    "cronitor": {
        "label": "Cronitor",
        "method": "get",
        "hint": "Paste the telemetry URL of the monitor.",
    },
    "webhook": {
        "label": "Generic webhook (JSON)",
        "method": "post",
        "hint": "Any endpoint accepting JSON. Receives the full health report.",
    },
    "custom": {
        "label": "Custom",
        "method": "get",
        "hint": "Build the call by hand using the placeholders below.",
    },
}


class MonitoringIntegration(models.Model):
    """A monitoring tool connected to this instance.

    Two directions are possible and they answer different questions:

      * pull - the tool asks the health endpoint. Answers "does it respond,
        and is it healthy?". The record is documentation: what is connected,
        and how it was set up.
      * push - this instance reports on a schedule. Answers "is the scheduler
        alive?", which no pull monitor can see, and works without exposing the
        instance to the tool.

    Several integrations can coexist. That is what makes swapping tools safe:
    connect the new one, check it receives, then remove the old one, never
    going unmonitored in between.
    """

    _name = "pdev.monitoring.integration"
    _description = "Monitoring integration"
    _order = "sequence, id"

    name = fields.Char(string="Name", required=True)
    sequence = fields.Integer(default=10)
    config_id = fields.Many2one(
        "pdev.instance.monitoring",
        string="Configuration",
        required=True,
        ondelete="cascade",
        default=lambda self: self.env["pdev.instance.monitoring"]._get_config().id,
    )
    active = fields.Boolean(default=True)
    tool = fields.Selection(
        [(key, preset["label"]) for key, preset in TOOL_PRESETS.items()],
        string="Tool",
        required=True,
        default="kuma",
    )
    tool_hint = fields.Char(string="Hint", compute="_compute_tool_hint")
    mode = fields.Selection(
        [
            ("push", "This instance reports (push)"),
            ("pull", "The tool asks (pull)"),
        ],
        string="Direction",
        required=True,
        default="push",
    )

    url = fields.Char(
        string="URL",
        help="Where the heartbeat is sent. Copied from the monitoring tool.",
    )
    interval_minutes = fields.Integer(
        string="Send every (min)",
        default=1,
        help="Keep it well below the interval the tool expects, so a single "
             "missed send does not raise a false alarm.",
    )

    # -- Custom dialect -----------------------------------------------------
    method = fields.Selection(
        [("get", "GET"), ("post", "POST")],
        string="Method",
        default="get",
    )
    url_template = fields.Char(
        string="URL template",
        help="Placeholders: {status} up/down, {status_raw} ok/degraded/error, "
             "{msg}, {ping}, {instance_uuid}, {database}.",
    )
    body_template = fields.Text(
        string="Body template",
        help="Optional JSON body. Same placeholders as the URL template.",
    )

    # -- Result of the last attempt ----------------------------------------
    last_sent_at = fields.Datetime(string="Last sent", readonly=True, copy=False)
    last_result = fields.Selection(
        [("success", "Delivered"), ("failure", "Failed")],
        string="Last result",
        readonly=True,
        copy=False,
    )
    last_error = fields.Char(string="Last error", readonly=True, copy=False)
    send_count = fields.Integer(string="Sends", readonly=True, copy=False, default=0)

    # Any change to the set of pushing tools changes how often the scheduled
    # action has to run - or whether it has to run at all.
    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env["pdev.instance.monitoring"]._sync_push_cron()
        return records

    def write(self, vals):
        result = super().write(vals)
        if {"mode", "interval_minutes", "active"} & set(vals):
            self.env["pdev.instance.monitoring"]._sync_push_cron()
        return result

    def unlink(self):
        result = super().unlink()
        self.env["pdev.instance.monitoring"]._sync_push_cron()
        return result

    @api.depends("tool")
    def _compute_tool_hint(self):
        for record in self:
            preset = TOOL_PRESETS.get(record.tool) or {}
            record.tool_hint = preset.get("hint", "")

    @api.onchange("tool")
    def _onchange_tool(self):
        preset = TOOL_PRESETS.get(self.tool) or {}
        self.method = preset.get("method", "get")

    @api.constrains("mode", "url", "url_template")
    def _check_destination(self):
        for record in self:
            if record.mode != "push":
                continue
            if record.tool == "custom" and not (record.url_template or record.url):
                raise UserError(
                    _("A custom push integration needs a URL template.")
                )
            if record.tool != "custom" and not record.url:
                raise UserError(
                    _("Paste the URL given by %s to send heartbeats.")
                    % (TOOL_PRESETS.get(record.tool, {}).get("label") or record.tool)
                )

    # =========================================================================
    # Building the call
    # =========================================================================
    def _placeholders(self, payload):
        healthy = payload.get("status") == "ok"
        failing = ", ".join(
            "%s=%s" % (name, entry.get("status"))
            for name, entry in (payload.get("checks") or {}).items()
            if entry.get("status") != "ok"
        )
        db_check = (payload.get("checks") or {}).get("db") or {}
        return {
            "{status}": "up" if healthy else "down",
            "{status_raw}": payload.get("status") or "",
            "{msg}": failing or (payload.get("status") or ""),
            "{ping}": str(db_check.get("ms", "")),
            "{instance_uuid}": payload.get("instance_uuid") or "",
            "{database}": payload.get("database") or self.env.cr.dbname,
        }

    def _render(self, template, values):
        """Substitute placeholders literally.

        str.format() is not an option: a JSON body is full of braces and would
        blow up on the first one that is not a placeholder.
        """
        if not template:
            return ""
        rendered = template
        for key, value in values.items():
            rendered = rendered.replace(key, value)
        return rendered

    def _build_call(self, payload):
        """Return (method, url, params, json_body) for this tool."""
        self.ensure_one()
        values = self._placeholders(payload)
        healthy = payload.get("status") == "ok"
        url = (self.url or "").strip()

        if self.tool == "kuma":
            return ("get", url, {
                "status": values["{status}"],
                "msg": values["{msg}"],
                "ping": values["{ping}"],
            }, None)

        if self.tool in ("healthchecks", "betterstack"):
            # Both signal a failure on a /fail suffix of the same URL.
            return ("get", url if healthy else url.rstrip("/") + "/fail", {}, None)

        if self.tool == "cronitor":
            return ("get", url, {
                "state": "complete" if healthy else "fail",
                "message": values["{msg}"],
            }, None)

        if self.tool == "webhook":
            # The most decoupled option: the receiver gets our own report and
            # decides what it means.
            return ("post", url, {}, payload)

        # Custom
        target = self._render(self.url_template or url, values)
        body = None
        if self.body_template:
            rendered = self._render(self.body_template, values)
            try:
                body = json.loads(rendered)
            except ValueError as error:
                raise UserError(
                    _("The body template is not valid JSON once filled in: %s") % error
                )
        return (self.method or "get", target, {}, body)

    # =========================================================================
    # Sending
    # =========================================================================
    def send_heartbeat(self, payload):
        """Deliver the report to every record in self. Never raises."""
        for record in self:
            if record.mode != "push":
                continue
            try:
                method, url, params, body = record._build_call(payload)
                if not url:
                    raise UserError(_("No URL configured."))
                response = requests.request(
                    method.upper(), url, params=params or None, json=body,
                    timeout=REQUEST_TIMEOUT,
                )
                response.raise_for_status()
            except Exception as error:  # noqa: BLE001
                # A monitoring tool that is down must not take the scheduler
                # with it, and must be visible here rather than in a log file.
                _logger.warning(
                    "Monitoring: heartbeat to %s failed: %s", record.name, error
                )
                record.sudo().write({
                    "last_sent_at": fields.Datetime.now(),
                    "last_result": "failure",
                    "last_error": str(error)[:250],
                    "send_count": record.send_count + 1,
                })
            else:
                record.sudo().write({
                    "last_sent_at": fields.Datetime.now(),
                    "last_result": "success",
                    "last_error": False,
                    "send_count": record.send_count + 1,
                })

    def action_send_test(self):
        """Send one heartbeat right now and report what happened."""
        self.ensure_one()
        if self.mode != "push":
            raise UserError(
                _("This integration is pull based: the tool asks, nothing is sent.")
            )
        payload = self.config_id.get_health_payload(use_cache=False)
        self.send_heartbeat(payload)
        self.invalidate_recordset(["last_result", "last_error", "last_sent_at"])
        if self.last_result == "success":
            message = _("Heartbeat delivered to %s.") % self.name
            kind = "success"
        else:
            message = _("Could not deliver: %s") % (self.last_error or "")
            kind = "danger"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"message": message, "type": kind, "sticky": False},
        }
