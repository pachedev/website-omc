# -*- coding: utf-8 -*-
import logging
import os
import shutil
import time
import uuid
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models, release, tools
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# Individual check results, from best to worst.
CHECK_OK = "ok"
CHECK_WARN = "warn"
CHECK_ERROR = "error"

# Aggregate status of the instance, derived from the individual checks.
STATUS_OK = "ok"
STATUS_DEGRADED = "degraded"
STATUS_ERROR = "error"

# Bumped whenever the payload changes shape, so a monitor (or a human reading
# a dashboard) can tell which contract an instance answers with.
PAYLOAD_SCHEMA = 2

# Wall clock of the moment this worker imported the module. Odoo runs several
# worker processes, so this is the uptime of the worker that happens to answer,
# not of the instance. Useful to spot a worker that keeps being recycled.
_WORKER_START = time.time()

# Full report cache, per worker process. Two monitors hitting the same endpoint
# (or one with a short interval) must not run disk_usage over and over.
_REPORT_CACHE = {"at": 0.0, "payload": None}


class InstanceMonitoring(models.Model):
    _name = "pdev.instance.monitoring"
    _description = "Instance monitoring configuration"

    name = fields.Char(
        string="Name", required=True, default="Instance monitoring"
    )
    instance_uuid = fields.Char(
        string="Instance UUID",
        readonly=True,
        copy=False,
        index=True,
        default=lambda self: str(uuid.uuid4()),
        help="Unique identifier of this instance, generated on install.",
    )
    api_key = fields.Char(
        string="API Key",
        readonly=True,
        copy=False,
        index=True,
        default=lambda self: str(uuid.uuid4()),
        help="Key authenticating the requests to the monitoring endpoint.",
    )
    active = fields.Boolean(
        string="Active",
        default=True,
        help="Unchecking this disables the endpoint: every request is rejected.",
    )

    # -- Checks -------------------------------------------------------------
    check_db = fields.Boolean(
        string="Database", default=True,
        help="Runs a trivial query and measures how long it takes. Catches a "
             "database that is down or saturated.",
    )
    check_filestore = fields.Boolean(
        string="Attachments (filestore)", default=True,
        help="Writes and deletes a temporary file where attachments live. "
             "Catches a volume that is missing or mounted read-only.",
    )
    check_sessions = fields.Boolean(
        string="Sessions", default=True,
        help="Same write test on the session directory. Catches a broken "
             "login on an instance that still answers HTTP normally.",
    )
    check_cron = fields.Boolean(
        string="Scheduled actions", default=True,
        help="Looks for scheduled actions past their due date. Catches a dead "
             "scheduler, which no external check can see from the outside.",
    )
    check_disk = fields.Boolean(
        string="Disk space", default=True,
        help="Free space on the partition holding the attachments. Catches an "
             "instance about to run out of room.",
    )
    check_updates = fields.Boolean(
        string="Pending updates", default=True,
        help="Catches modules left half installed or half upgraded.",
    )
    check_mail_queue = fields.Boolean(
        string="Mail queue", default=False,
        help="Catches outgoing mail piling up. Confirms the scheduler from "
             "the business side. Needs the Discuss module.",
    )

    # -- Thresholds ---------------------------------------------------------
    db_warn_ms = fields.Integer(
        string="Warn when a query takes over (ms)", default=1000,
    )
    cron_max_delay_minutes = fields.Integer(
        string="Report an action overdue after (min)", default=30,
        help="Grace period before an overdue scheduled action is reported. "
             "It is not how often actions must run: an instance whose most "
             "frequent action is daily stays healthy as long as nothing is "
             "past its due date.",
    )
    disk_warn_percent = fields.Integer(
        string="Warn when disk goes over (%)", default=85,
    )
    disk_crit_percent = fields.Integer(
        string="Fail when disk goes over (%)", default=95,
    )
    mail_queue_max_age_minutes = fields.Integer(
        string="Warn when mail waits over (min)", default=60,
    )

    # -- Endpoint behaviour -------------------------------------------------
    degraded_http_code = fields.Selection(
        [("503", "503 Service Unavailable"), ("200", "200 OK")],
        string="HTTP code when unhealthy",
        default="503",
        required=True,
        help="With 503 a plain HTTP check already marks the instance down. "
             "With 200 the status only travels in the body, and the tool has "
             "to inspect it with a JSON query.",
    )
    payload_detail = fields.Selection(
        [("full", "Full"), ("minimal", "Minimal")],
        string="Payload detail",
        default="full",
        required=True,
        help="Minimal hides versions, sizes and messages. The endpoint is "
             "publicly reachable, so it doubles as an information surface.",
    )
    cache_seconds = fields.Integer(
        string="Reuse results for (s)", default=30,
        help="How long a report is reused before the checks run again. "
             "Applies per worker process.",
    )
    rate_limit_per_minute = fields.Integer(
        string="Max requests per minute", default=60,
        help="Requests allowed per source per minute before answering 429. "
             "Counted per worker process, so it slows down hammering rather "
             "than enforcing an exact quota.",
    )
    allowed_ips = fields.Char(
        string="Allowed sources",
        help="Comma separated list of IPs or CIDR ranges. Empty means any "
             "source with a valid key. Behind a reverse proxy the address "
             "comes from a header a client can forge, so never rely on this "
             "as the only barrier: the API key is what protects the endpoint.",
    )
    internal_base_url = fields.Char(
        string="Internal address",
        help="How the monitoring tool reaches this instance from inside your "
             "network, for example http://my-project-odoo19:8069. Leave empty "
             "to use the public address of the instance.",
    )

    # -- Connected tools ----------------------------------------------------
    integration_ids = fields.One2many(
        "pdev.monitoring.integration",
        "config_id",
        string="Monitoring tools",
    )
    integration_count = fields.Integer(
        string="Tools", compute="_compute_integration_count",
    )

    # -- Live status --------------------------------------------------------
    health_status = fields.Selection(
        [(STATUS_OK, "Healthy"), (STATUS_DEGRADED, "Degraded"), (STATUS_ERROR, "Error")],
        string="Current status",
        compute="_compute_health",
    )
    health_checked_at = fields.Datetime(string="Checked at", compute="_compute_health")
    health_report = fields.Html(
        string="Checks", compute="_compute_health", sanitize=False,
    )

    # -- Last probe ---------------------------------------------------------
    last_probe_at = fields.Datetime(string="Last probe", readonly=True, copy=False)
    last_probe_ip = fields.Char(string="Last probe from", readonly=True, copy=False)
    last_probe_status = fields.Char(string="Last probe status", readonly=True, copy=False)
    probe_count = fields.Integer(string="Probes", readonly=True, copy=False, default=0)

    log_retention_days = fields.Integer(
        string="Keep history (days)", default=90,
        help="Status changes older than this are deleted by a scheduled action.",
    )

    _api_key_uniq = models.Constraint(
        "unique(api_key)", "The API Key must be unique.",
    )
    _instance_uuid_uniq = models.Constraint(
        "unique(instance_uuid)", "The instance UUID must be unique.",
    )

    # =========================================================================
    # Singleton
    # =========================================================================
    @api.model_create_multi
    def create(self, vals_list):
        # A second record means a second valid API key, and _get_config() would
        # then pick one of them arbitrarily.
        if self.search_count([]) or len(vals_list) > 1:
            raise ValidationError(
                _("Only one monitoring configuration can exist in an instance.")
            )
        return super().create(vals_list)

    @api.model
    def _get_config(self):
        """Return the singleton configuration record."""
        return self.sudo().search([], limit=1, order="id")

    def action_regenerate_api_key(self):
        self.ensure_one()
        self.api_key = str(uuid.uuid4())
        return True

    @api.model
    def _sync_push_cron(self):
        """Keep the heartbeat scheduled action in line with the integrations.

        It ships disabled and stays disabled while nothing pushes: waking a
        job every minute to find out there is nothing to send would be pure
        noise in the log.
        """
        cron = self.env.ref(
            "pdev_instance_monitoring.cron_push_heartbeat", raise_if_not_found=False
        )
        if not cron:
            return
        config = self._get_config()
        pushing = config.integration_ids.filtered(lambda i: i.mode == "push") if config \
            else self.env["pdev.monitoring.integration"]
        # The scheduler must run as often as the most impatient tool expects.
        interval = min(pushing.mapped("interval_minutes") or [1]) or 1
        cron.sudo().write({
            "active": bool(pushing),
            "interval_number": max(1, interval),
            "interval_type": "minutes",
        })

    def _compute_integration_count(self):
        for record in self:
            record.integration_count = len(record.integration_ids)

    # =========================================================================
    # Live status shown inside Odoo
    # =========================================================================
    @api.model
    def _check_labels(self):
        return {
            "db": _("Database"),
            "filestore": _("Attachments"),
            "sessions": _("Sessions"),
            "cron": _("Scheduled actions"),
            "disk": _("Disk space"),
            "updates": _("Pending updates"),
            "mail_queue": _("Mail queue"),
        }

    def _render_health_report(self, results):
        """One readable row per check, so the health is legible without curl."""
        labels = self._check_labels()
        styles = {
            CHECK_OK: ("text-success", "fa-check-circle"),
            CHECK_WARN: ("text-warning", "fa-exclamation-triangle"),
            CHECK_ERROR: ("text-danger", "fa-times-circle"),
        }
        if not results:
            return Markup("<p class='text-muted'>%s</p>") % _("No check is enabled.")
        rows = Markup("")
        for name, (status, detail, elapsed) in results.items():
            css, icon = styles.get(status, ("text-muted", "fa-question-circle"))
            note = detail or ""
            if elapsed is not None and not note:
                note = _("%s ms") % elapsed
            rows += Markup(
                "<tr>"
                "<td class='%s' style='width:2rem'><i class='fa %s'/></td>"
                "<td><strong>%s</strong></td>"
                "<td class='text-muted'>%s</td>"
                "</tr>"
            ) % (css, icon, labels.get(name, name), note)
        return Markup("<table class='table table-sm mb-0'><tbody>%s</tbody></table>") % rows

    def _compute_health(self):
        for record in self:
            results = record._run_checks()
            record.health_status = record._aggregate_status(results)
            record.health_checked_at = fields.Datetime.now()
            record.health_report = record._render_health_report(results)

    def action_run_checks(self):
        """Run the checks again right now, ignoring the cached report."""
        self.ensure_one()
        _REPORT_CACHE["payload"] = None
        self.invalidate_recordset(["health_status", "health_checked_at", "health_report"])
        # Reopening the record forces the client to read the computed fields
        # again; they are not stored, so nothing else would refresh them.
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_open_integrations(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Monitoring tools"),
            "res_model": "pdev.monitoring.integration",
            "view_mode": "list,form",
            "domain": [("config_id", "=", self.id)],
            "context": {"default_config_id": self.id},
        }

    def action_connect_tool(self):
        """Open the guided setup."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Connect a monitoring tool"),
            "res_model": "pdev.monitoring.connect",
            "view_mode": "form",
            "target": "new",
            "context": {"default_config_id": self.id},
        }

    # =========================================================================
    # Addresses handed to the monitoring tool
    # =========================================================================
    def base_url(self):
        """Address a monitoring tool should call, internal one first."""
        self.ensure_one()
        if self.internal_base_url:
            return self.internal_base_url.rstrip("/")
        public = self.env["ir.config_parameter"].sudo().get_param("web.base.url") or ""
        return public.rstrip("/")

    def endpoint_urls(self):
        self.ensure_one()
        base = self.base_url()
        return {
            "ping": "%s/pdev/instance/monitoring/ping" % base,
            "health": "%s/pdev/instance/monitoring" % base,
        }

    # =========================================================================
    # Checks
    # Every check returns (status, detail, milliseconds or None).
    # =========================================================================
    def _check_db(self):
        started = time.time()
        self.env.cr.execute("SELECT 1")
        self.env.cr.fetchone()
        elapsed = int((time.time() - started) * 1000)
        if elapsed > (self.db_warn_ms or 1000):
            return (CHECK_WARN, _("Query took %s ms") % elapsed, elapsed)
        return (CHECK_OK, "", elapsed)

    def _write_probe_file(self, directory):
        """Write and delete a temporary file. Returns an error message or ''."""
        if not directory:
            return _("Directory could not be resolved")
        if not os.path.isdir(directory):
            return _("Directory does not exist: %s") % directory
        probe = os.path.join(directory, ".pdev_monitoring_probe")
        try:
            with open(probe, "w") as handle:
                handle.write("ok")
            os.unlink(probe)
        except OSError as error:
            return _("Not writable: %s") % error
        return ""

    def _filestore_path(self):
        return tools.config.filestore(self.env.cr.dbname)

    def _sessions_path(self):
        # The session store is filesystem based in every supported setup; the
        # fallback keeps an exotic store from breaking the whole report.
        try:
            from odoo.http import root

            path = getattr(root.session_store, "path", None)
            if path:
                return path
        except Exception:  # noqa: BLE001
            pass
        return os.path.join(tools.config["data_dir"], "sessions")

    def _check_filestore(self):
        error = self._write_probe_file(self._filestore_path())
        return (CHECK_ERROR, error, None) if error else (CHECK_OK, "", None)

    def _check_sessions(self):
        error = self._write_probe_file(self._sessions_path())
        return (CHECK_ERROR, error, None) if error else (CHECK_OK, "", None)

    def _check_cron(self):
        """Detect a dead scheduler by looking for overdue actions.

        Measuring "how long since anything ran" would need some action to fire
        every few minutes; on an instance whose most frequent action is daily,
        a perfectly healthy scheduler looks dead. What actually proves the
        scheduler stopped is an action whose nextcall went by and was never
        rescheduled.
        """
        limit = self.cron_max_delay_minutes or 30
        # Read the table directly: this must stay cheap and must not depend on
        # the requesting user having access to ir.cron.
        self.env.cr.execute(
            """
            SELECT count(*),
                   EXTRACT(EPOCH FROM (now() at time zone 'UTC') - min(nextcall)) / 60
              FROM ir_cron
             WHERE active IS TRUE
               AND nextcall < (now() at time zone 'UTC') - make_interval(mins => %s)
            """,
            (limit,),
        )
        overdue, worst = self.env.cr.fetchone()
        if overdue:
            return (
                CHECK_ERROR,
                _("%(count)s scheduled actions overdue, the oldest by %(delay)s min")
                % {"count": overdue, "delay": int(worst or 0)},
                None,
            )

        self.env.cr.execute("SELECT max(lastcall) FROM ir_cron WHERE active IS TRUE")
        row = self.env.cr.fetchone()
        last = row[0] if row else None
        if not last:
            return (CHECK_OK, _("Nothing has run yet, nothing overdue"), None)
        delay = int((fields.Datetime.now() - last).total_seconds() / 60)
        return (CHECK_OK, _("Last run %s min ago") % delay, None)

    def _check_disk(self):
        path = self._filestore_path()
        # The filestore directory may not exist yet on a brand new instance:
        # walk up until something real is found.
        while path and not os.path.isdir(path):
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
        try:
            usage = shutil.disk_usage(path)
        except OSError as error:
            return (CHECK_WARN, _("Could not read disk usage: %s") % error, None)
        used_percent = int(usage.used * 100 / usage.total) if usage.total else 0
        detail = _("%(percent)s%% used, %(free)s GB free") % {
            "percent": used_percent,
            "free": round(usage.free / (1024 ** 3), 1),
        }
        if used_percent >= (self.disk_crit_percent or 95):
            return (CHECK_ERROR, detail, None)
        if used_percent >= (self.disk_warn_percent or 85):
            return (CHECK_WARN, detail, None)
        return (CHECK_OK, detail, None)

    def _check_updates(self):
        pending = self.env["ir.module.module"].sudo().search_count(
            [("state", "in", ("to upgrade", "to install", "to remove"))]
        )
        if pending:
            return (CHECK_WARN, _("%s modules left in a pending state") % pending, None)
        return (CHECK_OK, "", None)

    def _check_mail_queue(self):
        if "mail.mail" not in self.env:
            return (CHECK_OK, _("Discuss is not installed"), None)
        limit = fields.Datetime.now() - timedelta(
            minutes=self.mail_queue_max_age_minutes or 60
        )
        stuck = self.env["mail.mail"].sudo().search_count(
            [("state", "=", "outgoing"), ("create_date", "<", limit)]
        )
        if stuck:
            return (CHECK_WARN, _("%s messages stuck in the queue") % stuck, None)
        return (CHECK_OK, "", None)

    def _run_checks(self):
        """Run the enabled checks. Returns {name: (status, detail, ms)}."""
        self.ensure_one()
        runners = [
            ("db", self.check_db, self._check_db),
            ("filestore", self.check_filestore, self._check_filestore),
            ("sessions", self.check_sessions, self._check_sessions),
            ("cron", self.check_cron, self._check_cron),
            ("disk", self.check_disk, self._check_disk),
            ("updates", self.check_updates, self._check_updates),
            ("mail_queue", self.check_mail_queue, self._check_mail_queue),
        ]
        results = {}
        for name, enabled, runner in runners:
            if not enabled:
                continue
            try:
                results[name] = runner()
            except Exception as error:  # noqa: BLE001
                # A broken check must report a failure, never leak a traceback
                # through a public endpoint.
                _logger.exception("Monitoring check %s failed", name)
                results[name] = (CHECK_ERROR, _("Check failed: %s") % error, None)
        return results

    @api.model
    def _aggregate_status(self, results):
        statuses = [value[0] for value in results.values()]
        if CHECK_ERROR in statuses:
            return STATUS_ERROR
        if CHECK_WARN in statuses:
            return STATUS_DEGRADED
        return STATUS_OK

    # =========================================================================
    # Payloads
    # =========================================================================
    def _module_version(self):
        module = self.env["ir.module.module"].sudo().search(
            [("name", "=", "pdev_instance_monitoring")], limit=1
        )
        return module.latest_version or ""

    def get_health_payload(self, use_cache=True):
        """Full health report consumed by the external monitor."""
        self.ensure_one()
        now = time.time()
        ttl = self.cache_seconds or 0
        if use_cache and ttl and _REPORT_CACHE["payload"] is not None:
            if now - _REPORT_CACHE["at"] < ttl:
                return _REPORT_CACHE["payload"]

        results = self._run_checks()
        status = self._aggregate_status(results)
        minimal = self.payload_detail == "minimal"

        checks = {}
        for name, (check_status, detail, elapsed) in results.items():
            entry = {"status": check_status}
            if not minimal:
                if detail:
                    entry["detail"] = detail
                if elapsed is not None:
                    entry["ms"] = elapsed
            checks[name] = entry

        payload = {
            "status": status,
            "schema": PAYLOAD_SCHEMA,
            "instance_uuid": self.instance_uuid,
            "server_time": fields.Datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "checks": checks,
        }
        if not minimal:
            payload.update({
                "database": self.env.cr.dbname,
                "odoo_version": release.version,
                "module_version": self._module_version(),
                "worker_uptime_s": int(now - _WORKER_START),
            })

        _REPORT_CACHE["at"] = now
        _REPORT_CACHE["payload"] = payload
        return payload

    def get_ping_payload(self):
        """Cheap liveness answer: the database responds, nothing else."""
        self.ensure_one()
        status, _detail, elapsed = self._check_db()
        payload = {
            "status": STATUS_OK if status != CHECK_ERROR else STATUS_ERROR,
            "schema": PAYLOAD_SCHEMA,
        }
        if self.payload_detail != "minimal":
            payload["db_ms"] = elapsed
        return payload

    # Kept for backwards compatibility with the 19.0.1.x payload.
    def get_server_info(self):
        return self.get_health_payload()

    # =========================================================================
    # Probe bookkeeping
    # =========================================================================
    def register_probe(self, status, remote_addr):
        """Record that a monitor asked, and log status transitions.

        Writing on every probe would mean thousands of pointless UPDATEs a
        day, so it is throttled: only when the status changes, or every five
        minutes.
        """
        self.ensure_one()
        record = self.sudo()
        previous = record.last_probe_status
        now = fields.Datetime.now()
        changed = previous != status
        stale = (
            not record.last_probe_at
            or (now - record.last_probe_at).total_seconds() > 300
        )
        if changed:
            self.env["pdev.instance.monitoring.log"].sudo().create({
                "config_id": record.id,
                "previous_status": previous or "",
                "status": status,
                "source_ip": remote_addr or "",
            })
        if changed or stale:
            record.write({
                "last_probe_at": now,
                "last_probe_ip": remote_addr or "",
                "last_probe_status": status,
                "probe_count": record.probe_count + 1,
            })

    # =========================================================================
    # Scheduled actions
    # =========================================================================
    @api.model
    def _cron_push_heartbeat(self):
        """Report the health to every tool configured in push mode."""
        config = self._get_config()
        if not config:
            return
        pushing = config.integration_ids.filtered(lambda i: i.mode == "push")
        if not pushing:
            return
        try:
            payload = config.get_health_payload(use_cache=False)
        except Exception as error:  # noqa: BLE001
            # Even a broken report is worth sending: it says the instance is
            # in trouble, which is exactly what the tool needs to hear.
            _logger.exception("Monitoring heartbeat could not build the report")
            payload = {"status": STATUS_ERROR, "checks": {}, "error": str(error)}
        pushing.send_heartbeat(payload)

    @api.model
    def _cron_gc_logs(self):
        """Delete status history older than the configured retention."""
        config = self._get_config()
        days = (config.log_retention_days if config else 0) or 90
        limit = fields.Datetime.now() - timedelta(days=days)
        old = self.env["pdev.instance.monitoring.log"].sudo().search(
            [("create_date", "<", limit)]
        )
        if old:
            old.unlink()
