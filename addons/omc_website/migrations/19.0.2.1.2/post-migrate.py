# -*- coding: utf-8 -*-
"""Website logo and favicon from the OMC artwork instead of Odoo's defaults."""
from odoo import SUPERUSER_ID, api

from odoo.addons.omc_website.hooks import set_brand_images


def migrate(cr, version):
    set_brand_images(api.Environment(cr, SUPERUSER_ID, {}))
