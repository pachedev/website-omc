# -*- coding: utf-8 -*-
import base64
import logging

from odoo.tools import file_open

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


# Odoo's own pages that share a URL with ours: (Odoo page, our page, new URL).
ODOO_DEFAULT_PAGES = [
    ('website.homepage_page', 'omc_website.page_home', '/odoo-default-home'),
    ('website.contactus_page', 'omc_website.page_contact', '/odoo-default-contactus'),
    ('website.contactus_thanks', 'omc_website.page_contact_thanks', '/odoo-default-contactus-thank-you'),
]
# Odoo resets this one (not `noupdate`) on every update of `website`: our page
# is tied to the site instead, and site pages are served before generic ones.
PIN_TO_SITE = {'omc_website.page_contact_thanks'}


def retire_odoo_default_pages(env):
    """Move Odoo's default pages out of the way of ours.

    They are not deleted: they are `noupdate` data, and deleting them also
    deletes their XML ID, so the next update of `website` creates them again
    and they win over our pages on the same URL. Kept unpublished, unindexed
    and on another URL, updates leave them alone."""
    website = env['website'].search([], limit=1)
    for odoo_xmlid, our_xmlid, new_url in ODOO_DEFAULT_PAGES:
        odoo_page = env.ref(odoo_xmlid, raise_if_not_found=False)
        our_page = env.ref(our_xmlid, raise_if_not_found=False)
        if not odoo_page or not our_page or odoo_page == our_page:
            continue
        if odoo_page.url == our_page.url or odoo_page.is_published:
            odoo_page.write({'url': new_url, 'is_published': False, 'website_indexed': False})
            _logger.info('omc_website: Odoo page %s moved to %s and unpublished.', odoo_xmlid, new_url)
        if our_xmlid in PIN_TO_SITE and website and not our_page.website_id:
            our_page.website_id = website
            _logger.info('omc_website: page %s tied to website %s.', our_xmlid, website.id)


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


# PNG rendered from the master SVG artwork (kept outside the module): mail clients do not
# render SVG and Odoo converts the favicon to ICO with PIL, which cannot read SVG.
BRAND_IMAGES = {
    'logo': 'omc_website/static/src/img/omc_website_logo.png',
    'favicon': 'omc_website/static/src/img/omc_favicon.png',
}


def set_brand_images(env):
    """Website logo (mails, social preview) and favicon from our own artwork."""
    vals = {}
    for field, path in BRAND_IMAGES.items():
        with file_open(path, 'rb') as f:
            vals[field] = base64.b64encode(f.read())
    env['website'].search([]).write(vals)


def post_init_hook(env):
    """Configure palette, languages, website defaults, homepage and main menu."""
    apply_style_values(env)
    set_brand_images(env)
    lang_model = env['res.lang']
    lang_model._activate_lang('en_US')
    en = lang_model.search([('code', '=', 'en_US')], limit=1)
    es = lang_model.search([('code', '=', 'es_MX')], limit=1)

    setup_header_options(env)

    # Our pages own these URLs (duplicates would also break canonical/hreflang).
    retire_odoo_default_pages(env)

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
