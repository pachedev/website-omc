# -*- coding: utf-8 -*-
import logging
import re

from psycopg2.extras import Json

from odoo import SUPERUSER_ID, api

from odoo.addons.omc_website.hooks import remove_duplicate_menus, setup_header_options, use_default_header

_logger = logging.getLogger(__name__)

OLD = '/theme_nextbiz/static/src/img/'
NEW = '/omc_website/static/src/img/'
# Same theme image means a different screen depending on the page.
IMAGE_MAP = {
    'use-cases': {
        'app2-boost1.png': 'omc_screen_sales.webp',
        'app2-boost2.png': 'omc_screen_inventory.webp',
        'app2-activity.png': 'omc_screen_dashboard.webp',
        'app2-right-there.png': 'omc_screen_projects.webp',
    },
}

# Pages whose images become the phone mockups made from real app screenshots.
# Each <img> that shows one of these screens (theme image, screenshot uploaded
# in the editor, or an image from earlier builds) is rewritten as a whole, in
# every language of the site copy, so all languages show the same images.
APP_SCREENS = {
    'home': [
        (('app2-banner-mobile.png', 'Screenshot_1785795032', 'omc_screen_hero.webp'),
         'omc_screen_hero_app.webp',
         'Odoo Mobile Client welcome and add server screens on smartphones',
         'Pantallas de bienvenida y de agregar servidor de Odoo Mobile Client en smartphones'),
    ],
    'how-it-works': [
        (('app2-banner-mobile.png', 'Screenshot_1785795032', 'omc_screen_hero.webp'),
         'omc_screen_welcome.webp',
         'Odoo Mobile Client welcome screen on a smartphone',
         'Pantalla de bienvenida de Odoo Mobile Client en un smartphone'),
        (('app2-activity.png', 'Screenshot_1785796460', 'omc_screen_connect.webp'),
         'omc_screen_add_server.webp',
         'Add server screen to connect the app to a company Odoo server',
         'Pantalla para agregar el servidor Odoo de la empresa en la app'),
        (('app2-right-there.png', 'Screenshot_1785796859', 'omc_screen_projects.webp'),
         'omc_screen_notification.webp',
         'Phone notification with pending Odoo activities',
         'Notificación en el celular con actividades pendientes de Odoo'),
    ],
}
IMG_TAG = re.compile(r'<img\b[^>]*>')
STYLE_ATTR = re.compile(r'\sstyle="([^"]*)"')


def _app_screen_tag(tag, screens, lang):
    for markers, image, alt_en, alt_es in screens:
        if any(marker in tag for marker in markers):
            style = STYLE_ATTR.search(tag)
            style = style.group(1) if style else 'max-height: 380px;'
            alt = alt_es if lang.lstrip('_').startswith('es') else alt_en
            return f'<img class="img-fluid" style="{style}" src="{NEW}{image}" alt="{alt}"/>'
    return tag


def _replace_app_screens(cr):
    """Site copies of home and how-it-works: every language shows the mockups.

    Keys starting with "_" hold translations the editor left pending after an
    edit in another language; they get the same images."""
    cr.execute("SELECT id, key, arch_db FROM ir_ui_view WHERE website_id IS NOT NULL AND key = ANY(%s)",
               [['website.' + page for page in APP_SCREENS]])
    for view_id, key, arch in cr.fetchall():
        screens = APP_SCREENS[key.split('.', 1)[1]]
        fixed = {lang: IMG_TAG.sub(lambda m: _app_screen_tag(m.group(0), screens, lang), value)
                 for lang, value in arch.items()}
        if fixed != arch:
            cr.execute("UPDATE ir_ui_view SET arch_db = %s WHERE id = %s", [Json(fixed), view_id])
            _logger.info('omc_website: app screen images unified in view %s (%s).', view_id, key)


def _replace_theme_images(cr):
    """Pages edited in the website editor live as site-specific copies that a
    module update does not touch: point their theme images to our own. Only
    the src paths change (in every language), the rest of the edits stay."""
    # The theme's own views go away when the theme is uninstalled.
    cr.execute(
        "SELECT v.id, v.key FROM ir_ui_view v WHERE v.arch_db::text LIKE %s "
        "AND v.key NOT LIKE 'theme_nextbiz.%%' AND NOT EXISTS ("
        "SELECT 1 FROM ir_model_data d WHERE d.model = 'ir.ui.view' AND d.res_id = v.id "
        "AND d.module = 'theme_nextbiz')",
        ['%' + OLD + '%'],
    )
    for view_id, key in cr.fetchall():
        page = (key or '').split('.', 1)[-1]
        mapping = IMAGE_MAP.get(page)
        if not mapping:
            if page in APP_SCREENS:
                continue
            _logger.warning('omc_website: view %s (%s) still uses theme images.', view_id, key)
            continue
        for old, new in mapping.items():
            cr.execute(
                "UPDATE ir_ui_view SET arch_db = replace(arch_db::text, %s, %s)::jsonb WHERE id = %s",
                [OLD + old, NEW + new, view_id],
            )
        _logger.info('omc_website: theme images replaced in view %s (%s).', view_id, key)


def _update_version_texts(cr):
    """Supported range moves to Odoo 20+, in every language: the module update
    changes the English source, but the es_MX text keeps "19+" (Odoo carries the
    old translation over to the similar new term and the .po does not overwrite
    it), and site-specific page copies are not touched at all."""
    cr.execute(
        "UPDATE ir_ui_view SET arch_db = replace(arch_db::text, '19+', '20+')::jsonb "
        "WHERE arch_db::text LIKE '%%Odoo%%19+%%' RETURNING id, key"
    )
    for view_id, key in cr.fetchall():
        _logger.info('omc_website: supported versions updated in view %s (%s).', view_id, key)
    # Odoo App Store links point to the latest supported series (20.0).
    cr.execute(
        "UPDATE ir_ui_view SET arch_db = replace(arch_db::text, 'apps/modules/19.0/', 'apps/modules/20.0/')::jsonb "
        "WHERE arch_db::text LIKE '%%apps/modules/19.0/%%'"
    )
    cr.execute(
        "UPDATE ir_ui_view SET website_meta_description = replace(website_meta_description::text, '19+', '20+')::jsonb "
        "WHERE website_meta_description::text LIKE '%%Odoo%%19+%%'"
    )


VERSION_SELECT_ES = [
    ('— Select an option —', '— Selecciona una opción —'),
    ('Odoo 14 or older</option>', 'Odoo 14 o anterior</option>'),
    ('I am not sure</option>', 'No estoy seguro</option>'),
    ("I don't have Odoo yet</option>", 'Aún no tengo Odoo</option>'),
]


def _update_version_select(cr):
    """Contact form: Odoo 20 joins the version list.

    Site-specific copies of the page do not get the new option from the
    module, and the es_MX text of the select loses its translation because the
    whole select is one term whose English source changed."""
    cr.execute(
        "UPDATE ir_ui_view SET arch_db = replace(arch_db::text, "
        "'<option value=\\\"19\\\">Odoo 19</option>', "
        "'<option value=\\\"20\\\">Odoo 20</option><option value=\\\"19\\\">Odoo 19</option>')::jsonb "
        "WHERE arch_db::text LIKE '%%omcOdooVersion%%' "
        "AND strpos(arch_db::text, '<option value=\\\"20\\\">') = 0 RETURNING id, key"
    )
    for view_id, key in cr.fetchall():
        _logger.info('omc_website: Odoo 20 option added in view %s (%s).', view_id, key)
    cr.execute(
        "SELECT id, arch_db->>'es_MX' FROM ir_ui_view "
        "WHERE arch_db::text LIKE '%%omcOdooVersion%%' AND arch_db ? 'es_MX'"
    )
    for view_id, arch in cr.fetchall():
        fixed = arch
        for en, es in VERSION_SELECT_ES:
            fixed = fixed.replace(en, es)
        if fixed != arch:
            cr.execute(
                "UPDATE ir_ui_view SET arch_db = jsonb_set(arch_db, '{es_MX}', to_jsonb(%s::text)) WHERE id = %s",
                (fixed, view_id),
            )
            _logger.info('omc_website: Spanish version list restored in view %s.', view_id)


def migrate(cr, version):
    """Move from theme_nextbiz's header 8 to the module's own header.

    The CTA extension created on top of the theme header goes away (it would
    block the theme views from being removed), and Odoo's header options are
    set for the new header. The theme itself is removed afterwards with
    tools/quitar_tema_nextbiz.py.
    """
    _replace_theme_images(cr)
    _replace_app_screens(cr)
    _update_version_texts(cr)
    _update_version_select(cr)
    env = api.Environment(cr, SUPERUSER_ID, {})
    ctas = env['ir.ui.view'].with_context(active_test=False).search([('key', '=', 'omc_website.header_cta')])
    if ctas:
        ctas.unlink()
        _logger.info('omc_website: %s header CTA view(s) on the theme header removed.', len(ctas))
    use_default_header(env)
    setup_header_options(env)
    remove_duplicate_menus(env)
