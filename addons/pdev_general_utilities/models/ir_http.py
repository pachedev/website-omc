# -*- coding: utf-8 -*-
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        result = super().session_info()
        # El menú de usuario oculta "Instalar aplicación" salvo que se active en Ajustes.
        result['pdev_show_install_app'] = self.env['ir.config_parameter'].sudo().get_param(
            'pdev_general_utilities.show_install_app') in ('True', '1')
        return result
