# -*- coding: utf-8 -*-
{
    "name": "Pachedev - Instance Monitoring",
    "summary": "Health endpoint and heartbeat of this instance for any external monitoring tool.",
    "description": """
Lets an external monitoring tool tell whether this Odoo instance is healthy,
without tying the instance to any particular product.

Answering HTTP 200 only proves that a worker is alive, so the endpoint runs
real checks instead: database, attachments, sessions, scheduled actions, disk
space, pending module updates and outgoing mail queue. A failing check turns
the aggregate status into "degraded" or "error", and the endpoint answers 503
so that a plain HTTP check already sees the instance as down.

Two directions are supported, and they answer different questions:

  * The tool asks (pull) - two routes, one cheap for a short interval and one
    running every check for a longer one. Plain HTTP and JSON, so anything
    able to call a URL can watch the instance.
  * The instance reports (push) - a heartbeat sent on a schedule. Proves the
    scheduler is alive, which no external check can see, and works without
    exposing the instance to the tool.

Push destinations are records, not code: Uptime Kuma, Healthchecks.io, Better
Stack, Cronitor, a generic JSON webhook, or a fully custom call. Several can
coexist, so switching tools means connecting the new one and removing the old
one, never going unmonitored in between.

The health of the instance is also visible from inside Odoo, with a check now
button, and a guided setup hands over every value ready to paste into the
tool of your choice.
""",
    "author": "Pachedev",
    "website": "https://pachedev.com",
    "support": "contact@pachedev.com",
    "category": "Administration",
    "version": "19.0.3.0.0",
    "license": "Other proprietary",
    "depends": ["base"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/monitoring_data.xml",
        "data/ir_cron.xml",
        "views/instance_monitoring_views.xml",
        "views/monitoring_integration_views.xml",
        "views/monitoring_log_views.xml",
        "wizard/connect_wizard_views.xml",
        "menus/menus.xml",
    ],
    "installable": True,
    "auto_install": False,
    "application": True,
}
