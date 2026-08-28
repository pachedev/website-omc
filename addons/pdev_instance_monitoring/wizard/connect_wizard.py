# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.monitoring_integration import TOOL_PRESETS


class MonitoringConnect(models.TransientModel):
    """Guided setup of a monitoring tool.

    Two steps. First: which tool, and which direction. Second: everything
    that has to be pasted into that tool, ready to copy - no need to know how
    the endpoint works, or to build a URL by hand.
    """

    _name = "pdev.monitoring.connect"
    _description = "Connect a monitoring tool"

    state = fields.Selection(
        [("choose", "Choose"), ("done", "Ready")],
        default="choose",
    )
    config_id = fields.Many2one(
        "pdev.instance.monitoring",
        string="Configuration",
        required=True,
        default=lambda self: self.env["pdev.instance.monitoring"]._get_config().id,
    )
    name = fields.Char(string="Name", required=True, default="Monitoring")
    tool = fields.Selection(
        [(key, preset["label"]) for key, preset in TOOL_PRESETS.items()],
        string="Which tool do you use?",
        required=True,
        default="kuma",
    )
    tool_hint = fields.Char(compute="_compute_tool_hint")
    mode = fields.Selection(
        [
            ("pull", "The tool asks this instance (recommended)"),
            ("push", "This instance reports to the tool"),
        ],
        string="How do they talk?",
        required=True,
        default="pull",
        help="Asking answers 'is it healthy?'. Reporting answers 'is the "
             "scheduler alive?' and works without exposing the instance. "
             "Setting up both is a good idea.",
    )
    url = fields.Char(
        string="URL given by the tool",
        help="Only needed when this instance reports: the tool gives you a "
             "URL to call.",
    )
    interval_minutes = fields.Integer(string="Send every (min)", default=1)

    integration_id = fields.Many2one("pdev.monitoring.integration", readonly=True)
    instructions = fields.Html(readonly=True, sanitize=False)

    @api.depends("tool")
    def _compute_tool_hint(self):
        for record in self:
            record.tool_hint = (TOOL_PRESETS.get(record.tool) or {}).get("hint", "")

    # =========================================================================
    # Steps
    # =========================================================================
    def action_connect(self):
        self.ensure_one()
        if self.mode == "push" and not self.url:
            raise UserError(
                _("Paste the URL the tool gave you, or choose the other direction.")
            )
        integration = self.env["pdev.monitoring.integration"].create({
            "name": self.name,
            "config_id": self.config_id.id,
            "tool": self.tool,
            "mode": self.mode,
            "url": self.url or False,
            "interval_minutes": self.interval_minutes or 1,
            "method": (TOOL_PRESETS.get(self.tool) or {}).get("method", "get"),
        })
        self.write({
            "integration_id": integration.id,
            "state": "done",
            "instructions": self._build_instructions(),
        })
        return self._reopen()

    def action_send_test(self):
        self.ensure_one()
        if not self.integration_id:
            raise UserError(_("Connect the tool first."))
        return self.integration_id.action_send_test()

    def _reopen(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    # =========================================================================
    # What to paste where
    # =========================================================================
    def _build_instructions(self):
        self.ensure_one()
        config = self.config_id
        urls = config.endpoint_urls()
        label = (TOOL_PRESETS.get(self.tool) or {}).get("label") or self.tool

        def row(title, value, note=""):
            return {"title": title, "value": value, "note": note}

        if self.mode == "pull":
            unhealthy = _("marks the instance down") if config.degraded_http_code == "503" \
                else _("only visible in the body")
            rows = [
                row(_("Address to check every minute"), urls["ping"],
                    _("Cheap: one query. Answers whether the instance is alive.")),
                row(_("Address to check every 5 minutes"), urls["health"],
                    _("Runs every enabled check. Answers whether it is healthy.")),
                row(_("Header to send"), "X-API-KEY: %s" % (config.api_key or ""),
                    _("Some tools ask for it as a JSON object: "
                      '{"X-API-KEY": "%s"}') % (config.api_key or "")),
                row(_("Accepted status codes"), "200-299",
                    _("Unhealthy answers %(code)s, which %(effect)s.")
                    % {"code": config.degraded_http_code, "effect": unhealthy}),
                row(_("If your tool reads JSON instead"), "$.status = ok",
                    _("Per check: $.checks.cron.status, $.checks.disk.status, and so on. "
                      "Then accept 200-599, or the unhealthy code alone would take "
                      "every one of those checks down at once.")),
            ]
            intro = _("Create a check in %s and paste these values.") % label
        else:
            rows = [
                row(_("Reporting to"), self.url or "",
                    _("Every %s minutes, as long as the scheduler is alive.")
                    % (self.interval_minutes or 1)),
                row(_("What it proves"), _("The scheduler is running"),
                    _("If it stops, the heartbeat stops and the tool raises the alarm. "
                      "No external check can see that.")),
            ]
            intro = _("This instance will now report to %s on its own.") % label

        # Built as a plain table: readable, copyable, and it survives whatever
        # the tool of the day calls its fields.
        body = Markup("")
        for entry in rows:
            body += Markup(
                "<tr>"
                "<td class='text-muted' style='width:16rem'>%s</td>"
                "<td><code style='user-select:all'>%s</code>"
                "<div class='text-muted small'>%s</div></td>"
                "</tr>"
            ) % (entry["title"], entry["value"], entry["note"])

        # The public address of an instance is often useless to a tool running
        # next to it: "localhost" means the tool itself. Say so before the URL
        # gets pasted and the check fails for no visible reason.
        warning = Markup("")
        if self.mode == "pull" and not config.internal_base_url:
            notice = _(
                "These addresses come from the public URL of this instance (%s). "
                "If your monitoring tool runs somewhere else, fill in "
                "\"Internal address\" under Connection and open this again."
            ) % config.base_url()
            warning = Markup("<div class='alert alert-warning' role='alert'>%s</div>") % notice

        return Markup(
            "<p>%s</p>%s<table class='table table-sm'><tbody>%s</tbody></table>"
            "<p class='text-muted'>%s</p>"
        ) % (
            intro,
            warning,
            body,
            _("Nothing here is specific to one product: it is plain HTTP and JSON. "
              "Changing tools later means connecting the new one and removing this one."),
        )
