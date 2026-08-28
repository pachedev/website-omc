# -*- coding: utf-8 -*-
"""Move the single push destination into the integrations model.

Version 2 kept the push URL in three fields on the configuration record, in
the dialect of one specific tool. Version 3 turns each destination into a
record with its own adapter, so a tool can be swapped without touching code.

The old columns are still in the table at this point (Odoo does not drop
removed fields), so they are read with plain SQL.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return

    cr.execute(
        """
        SELECT column_name FROM information_schema.columns
         WHERE table_name = 'pdev_instance_monitoring'
           AND column_name IN ('push_enabled', 'push_url', 'push_interval_minutes')
        """
    )
    if len(cr.fetchall()) < 3:
        return  # nothing to carry over

    cr.execute(
        """
        SELECT id, push_enabled, push_url, push_interval_minutes
          FROM pdev_instance_monitoring
         WHERE push_url IS NOT NULL AND push_url != ''
        """
    )
    for config_id, enabled, url, interval in cr.fetchall():
        cr.execute(
            """
            INSERT INTO pdev_monitoring_integration
                (name, sequence, config_id, active, tool, mode, url,
                 interval_minutes, method, send_count, create_uid, create_date,
                 write_uid, write_date)
            VALUES (%s, 10, %s, %s, 'kuma', 'push', %s, %s, 'get', 0,
                    1, now() at time zone 'UTC', 1, now() at time zone 'UTC')
            """,
            ("Uptime Kuma", config_id, bool(enabled), url, max(1, interval or 1)),
        )
        _logger.info(
            "Monitoring: push destination of config %s moved to an integration",
            config_id,
        )
