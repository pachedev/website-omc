# Copyright © Pachedev (https://pachedev.com)
# License OPL-1 (https://www.odoo.com/documentation/19.0/legal/licenses.html).

from odoo import fields, models


class Website(models.Model):
    _inherit = "website"

    gtm_container_key = fields.Char(string='Container ID')

    def gtm_get_key(self):
        self.ensure_one()
        return self.gtm_container_key or ''
