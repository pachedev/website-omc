# -*- coding: utf-8 -*-
{
    "name": "Pachedev - General Utilities",
    "category": "Extra Tools",
    "version": "20.0.1.1.0",
    "author": "Pachedev",
    "maintainer": "Pachedev",
    "company": "Pachedev",
    "website": "https://pachedev.com",
    "depends": ["base", "base_setup", "web", "auth_signup", "auth_passkey", "base_install_request"],
    "summary": """
		Allows to customize odoo authentication pages and hide menus to specific users.
	""",
    "description": """
		Allows to customize the login, signup and reset password pages with a configurable orientation and backgroup as well as to place an icon to see the password and hide menus to specific users.
	""",
    "data": [
        # Security
        "security/ir.access.csv",
        # Views
        "views/res_config_settings_views.xml",
        "views/auth_layout_templates.xml",
        "views/res_users_views.xml",
        "views/web_background_image_views.xml",
        # Menus
        "menus/menus.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "pdev_general_utilities/static/src/css/web_styles.css",
        ],
        "web.assets_backend": [
            "pdev_general_utilities/static/src/css/general_styles.css",
            "pdev_general_utilities/static/src/scss/navbar.scss",
            "pdev_general_utilities/static/src/scss/custom_colors.scss",
            "pdev_general_utilities/static/src/js/user_menu/user_menu.js",
            "pdev_general_utilities/static/src/js/dialog/save_confirmation_dialog.js",
            "pdev_general_utilities/static/src/js/dialog/save_confirmation_dialog.xml",
            "pdev_general_utilities/static/src/views/form/edit_mode/form_edit_mode.js",
            "pdev_general_utilities/static/src/views/form/edit_mode/form_edit_mode.xml",
            "pdev_general_utilities/static/src/views/form/edit_mode/form_edit_mode.scss",
        ],
    },
    "images": [],
    "license": "OPL-1",
    "installable": True,
    "auto_install": False,
    "application": False,
    "post_init_hook": "load_default_background_image",
    "uninstall_hook": "remove_system_parameters",
}
