# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)

# Download stays out of the main menu: the header CTA already covers it. FAQ is
# abbreviated in both languages so the menu still fits on one line.
MENU_ITEMS = [
    # (en_US, es_MX, url, sequence)
    ('Home', 'Inicio', '/', 10),
    ('How it works', 'Cómo funciona', '/how-it-works', 20),
    ('Use cases', 'Casos de uso', '/use-cases', 30),
    ('Pricing', 'Precios', '/pricing', 40),
    ('FAQ', 'FAQ', '/faq', 50),
    ('Contact us', 'Contáctanos', '/contactus', 60),
]


# Odoo's own header elements this design does not use.
HEADER_OPTIONS_OFF = (
    'website.header_search_box',
    'website.header_text_element',
    'website.header_call_to_action',
    'website.header_social_links',
)
LAYOUT_OPTIONS_ON = (
    'website.option_footer_scrolltop',
)


def setup_header_options(env):
    """Switch Odoo's header/footer options to what the design uses, per site."""
    for website in env['website'].search([]):
        Site = website.with_context(website_id=website.id)
        for key, active in [(k, False) for k in HEADER_OPTIONS_OFF] + [(k, True) for k in LAYOUT_OPTIONS_ON]:
            view = Site.viewref(key, raise_if_not_found=False)
            if view and view.active != active:
                view.with_context(website_id=website.id).write({'active': active})


def remove_duplicate_menus(env):
    """Keep one site menu per name and URL.

    Updating `website` re-creates its default Home and Contact us menus and
    copies them into every site menu, next to the ones this module created."""
    Menu = env['website.menu'].with_context(lang='en_US')
    for website in env['website'].search([]):
        seen = set()
        for menu in Menu.browse(website.menu_id.child_id.ids).sorted('id'):
            key = (menu.name, menu.url)
            if key in seen:
                _logger.info('omc_website: duplicate menu %s (%s %s) removed.', menu.id, menu.name, menu.url)
                menu.unlink()
            else:
                seen.add(key)


def use_default_header(env):
    """Turn off theme_nextbiz header/footer templates and turn on Odoo's default
    header for every site (the module's own header inherits from it)."""
    View = env['ir.ui.view'].with_context(active_test=False)
    theme_layouts = View.search([
        ('key', '=like', 'theme_nextbiz.%'),
        ('active', '=', True),
        '|', ('key', 'ilike', 'header'), ('key', 'ilike', 'footer'),
    ])
    theme_layouts.write({'active': False})
    for website in env['website'].search([]):
        view = website.with_context(website_id=website.id).viewref(
            'website.template_header_default', raise_if_not_found=False)
        if view and not view.active:
            view.with_context(website_id=website.id).write({'active': True})


def apply_style_values(env):
    """Palette, fonts and layout through the editor's own mechanism.

    Same approach as the Website customize panel: the values are persisted as
    an SCSS customization (user_values.scss).
    """
    env['website.assets'].make_scss_customization(
        '/website/static/src/scss/options/user_values.scss',
        {
            'color-palettes-name': "'omc-1'",
            'font': "'Lato'",
            'headings-font': "'Raleway'",
            'navbar-font': "'Lato'",
            'buttons-font': "'Lato'",
            'header-template': "'default'",
            'footer-template': "'default'",
            'footer-scrolltop': 'true',
        },
    )


def post_init_hook(env):
    """Configure palette, languages, website defaults, homepage and main menu."""
    apply_style_values(env)
    lang_model = env['res.lang']
    lang_model._activate_lang('en_US')
    en = lang_model.search([('code', '=', 'en_US')], limit=1)
    es = lang_model.search([('code', '=', 'es_MX')], limit=1)

    setup_header_options(env)

    # Our pages own these URLs; drop the default/theme pages that shipped on
    # them (duplicate URLs would also break canonical/hreflang resolution).
    for url, xmlid in [
        ('/', 'omc_website.page_home'),
        ('/contactus-thank-you', 'omc_website.page_contact_thanks'),
    ]:
        page = env.ref(xmlid)
        env['website.page'].search([
            ('url', '=', url), ('id', '!=', page.id),
        ]).unlink()

    # This site has no blog.
    env['website.menu'].search([('url', 'like', '/blog')]).unlink()

    # Theme demo pages we do not use: unpublish so they stop being reachable
    # and drop out of the sitemap.
    env['website.page'].search([
        ('url', 'in', ['/coming-soon', '/help-center', '/thank-you']),
    ]).write({'is_published': False, 'website_indexed': False})

    # /go/odoo is a redirect, not content: keep crawlers off it.
    site = env['website'].search([], limit=1)
    robots = site.robots_txt or ''
    for rule in ('Disallow: /blog', 'Disallow: /go'):
        if rule not in robots:
            robots = (robots.rstrip() + '\n' + rule).strip()
    site.robots_txt = robots

    # The sitemap is cached in attachments; drop it so the next request rebuilds
    # it from the pages that are actually published.
    env['ir.attachment'].sudo().search([('name', 'like', 'sitemap')]).unlink()

    # Brand mailbox: contact form (email_to) and any outgoing mail identity.
    env['res.company'].search([]).filtered(lambda c: not c.email).write({
        'email': 'contact@pachedev.com',
    })

    for website in env['website'].search([]):
        vals = {
            'name': 'Odoo Mobile Client',
            'homepage_url': False,
            'domain': 'https://omc.pachedev.com',
        }
        if en:
            vals['default_lang_id'] = en.id
            lang_ids = en.ids + (es.ids if es else [])
            vals['language_ids'] = [(6, 0, lang_ids)]
        website.write(vals)

        top_menu = website.menu_id
        if not top_menu:
            continue
        top_menu.child_id.unlink()
        for name_en, name_es, url, sequence in MENU_ITEMS:
            menu = env['website.menu'].with_context(lang='en_US').create({
                'name': name_en,
                'url': url,
                'sequence': sequence,
                'parent_id': top_menu.id,
                'website_id': website.id,
            })
            if es:
                menu.with_context(lang='es_MX').name = name_es
