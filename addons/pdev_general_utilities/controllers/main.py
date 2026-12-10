# -*- coding: utf-8 -*-
import re

from odoo import http
from odoo.http import request
from odoo.addons.auth_signup.controllers.main import AuthSignupHome

MODULE = 'pdev_general_utilities'
STYLES = ('left', 'middle', 'right')


def _hex_to_rgb(hex_color):
    hex_color = (hex_color or '#000000').lstrip('#')
    if len(hex_color) != 6:
        return (0, 0, 0)
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def _theme_values(params):
    """Valores del layout de autenticación configurados en Ajustes."""
    top = params.get_str(f'{MODULE}.gradient_top_color') or '#000000'
    bottom = params.get_str(f'{MODULE}.gradient_bottom_color') or '#000000'
    border = params.get_str(f'{MODULE}.credential_border')

    video_id = ''
    match = re.search(
        r'(?:v=|/embed/|youtu\.be/)([\w-]{11})',
        params.get_str(f'{MODULE}.video'),
    )
    if match:
        video_id = match.group(1)

    background_src = ''
    image_id = params.get_int(f'{MODULE}.web_background_image_id')
    if params.get_str(f'{MODULE}.background') == 'image' and image_id:
        background_src = f'/web/image/web.background.image/{image_id}/image'

    return {
        'background_src': background_src,
        'background_color': params.get_str(f'{MODULE}.color'),
        'accent_color': params.get_str(f'{MODULE}.credential_element_color') or '#596773',
        'card_opacity': params.get_int(f'{MODULE}.credential_opacity', 70) / 100,
        'card_background': '#F8F9FA' if border in ('with', '') else 'transparent',
        'gradient_top': '%s, %s, %s' % _hex_to_rgb(top),
        'gradient_top_opacity': params.get_int(f'{MODULE}.gradient_top_opacity'),
        'gradient_bottom': '%s, %s, %s' % _hex_to_rgb(bottom),
        'gradient_bottom_opacity': params.get_int(f'{MODULE}.gradient_bottom_opacity'),
        'video': video_id,
    }


class PdevAuthHome(AuthSignupHome):
    """Aplica el estilo configurado a login, registro y restablecer contraseña.

    Las páginas las genera el núcleo; aquí solo se agregan al contexto los
    valores del layout. La plantilla que hereda web.login_layout decide si
    envuelve el formulario con el estilo propio.
    """

    def _pdev_style_response(self, response):
        if not getattr(response, 'is_qweb', False):
            return response
        params = request.env['ir.config_parameter'].sudo()
        qcontext = response.qcontext
        qcontext['disable_footer'] = qcontext.get('disable_footer') or params.get_bool(
            f'{MODULE}.web_remove_powered_by'
        )
        qcontext['pdev_disable_passkey'] = params.get_bool(f'{MODULE}.disable_passkey')

        style = params.get_str(f'{MODULE}.login_style')
        if style not in ('', 'default'):
            qcontext['pdev_login_style'] = style if style in STYLES else 'middle'
            qcontext['pdev_theme'] = _theme_values(params)
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Content-Security-Policy'] = "frame-ancestors 'self'"
        return response

    @http.route()
    def web_login(self, *args, **kw):
        return self._pdev_style_response(super().web_login(*args, **kw))

    @http.route()
    def web_auth_signup(self, *args, **kw):
        return self._pdev_style_response(super().web_auth_signup(*args, **kw))

    @http.route()
    def web_auth_reset_password(self, *args, **kw):
        return self._pdev_style_response(super().web_auth_reset_password(*args, **kw))
