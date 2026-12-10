# Copyright © Pachedev (https://pachedev.com)
# License OPL-1 (https://www.odoo.com/documentation/master/legal/licenses.html#odoo-apps).

{
    'name': 'Google Tag Manager',
    'version': '20.0.1.0.1',
    'category': 'Website',
    'author': 'Pachedev',
    'website': 'https://pachedev.com',
    'license': 'OPL-1',
    'summary': 'Google Tag Manager - GTM script',
    'images': ['static/description/icon.png'],
    'depends': [
        'website',
    ],
    'data': [
        'views/res_config_settings_views.xml',
        'views/website_templates.xml',
    ],
    'assets': {
        # Loads GTM immediately after the visitor explicitly accepts Odoo's
        # optional-cookie category.  Until then the server omits GTM entirely.
        'web.assets_frontend': [
            'pdev_google_tag/static/src/js/gtm_consent.js',
        ],
    },
    'support': 'contact@pachedev.com',
    'application': True,
    'installable': True,
    'auto_install': False,
}
