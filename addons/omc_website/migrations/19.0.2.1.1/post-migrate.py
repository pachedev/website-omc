# -*- coding: utf-8 -*-
"""Odoo's default home and contact pages came back with an update of `website`
and took over /contactus: move them out of the way of ours."""
from odoo import SUPERUSER_ID, api

from odoo.addons.omc_website.hooks import retire_odoo_default_pages


def migrate(cr, version):
    retire_odoo_default_pages(api.Environment(cr, SUPERUSER_ID, {}))
