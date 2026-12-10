# Copyright © Pachedev (https://pachedev.com)
# Software privado de uso interno; ver LICENSE.

from odoo import fields, models


class Website(models.Model):
    _inherit = "website"

    gtm_container_key = fields.Char(string='Container ID')

    def gtm_get_key(self):
        self.ensure_one()
        return self.gtm_container_key or ''
