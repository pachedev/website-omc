# -*- coding: utf-8 -*-
from odoo import fields, models


class InstanceMonitoringLog(models.Model):
    """History of health status changes.

    Only transitions are stored (ok -> degraded -> ok), never every probe.
    The point is to answer "what happened last night" from inside Odoo,
    without depending on the retention of the external monitor.
    """

    _name = "pdev.instance.monitoring.log"
    _description = "Instance monitoring history"
    _order = "create_date desc, id desc"
    _rec_name = "status"

    config_id = fields.Many2one(
        "pdev.instance.monitoring",
        string="Configuration",
        required=True,
        ondelete="cascade",
        index=True,
    )
    previous_status = fields.Char(string="Previous status", readonly=True)
    status = fields.Char(string="Status", required=True, readonly=True, index=True)
    source_ip = fields.Char(string="Source", readonly=True)
    detail = fields.Text(string="Detail", readonly=True)
