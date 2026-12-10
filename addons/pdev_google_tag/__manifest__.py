# Copyright © Pachedev (https://pachedev.com)
# Software privado de uso interno; ver LICENSE.

{
    'name': 'Google Tag Manager',
    'version': '19.0.1.0.1',
    'category': 'Website',
    'author': 'Pachedev',
    'website': 'https://pachedev.com',
    'license': 'Other proprietary',
    'summary': 'Google Tag Manager - GTM script',
    'images': ['static/description/icon.png'],
    'depends': [
        'website',
    ],
    'data': [
        'views/res_config_settings_views.xml',
        'views/website_templates.xml',
    ],
    'support': 'contact@pachedev.com',
    'application': True,
    'installable': True,
    'auto_install': False,
}
