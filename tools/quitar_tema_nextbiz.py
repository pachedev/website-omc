"""Quita theme_nextbiz del sitio y desinstala el tema y website_blog.

Correr con `odoo shell` DESPUÉS de actualizar omc_website a 19.0.2.1.0 (que ya no
depende del tema y trae su propio encabezado):

    odoo shell -c /tmp/odoo-runtime.conf -d <base> --no-http < tools/quitar_tema_nextbiz.py

Al quitar un tema Odoo reinicia la configuración de estilo; por eso se vuelven a
aplicar paleta, fuentes, plantillas nativas y opciones del encabezado.
website_blog solo llegó como dependencia del tema: el sitio no tiene blog.
"""
from odoo.addons.omc_website.hooks import apply_style_values, setup_header_options, use_default_header

website = env["website"].search([], limit=1)
theme = env["ir.module.module"].search([("name", "=", "theme_nextbiz")])
print("Tema actual:", website.theme_id.name or "(ninguno)")
use_default_header(env)
env.cr.commit()
if website.theme_id:
    theme.with_context(website_id=website.id)._theme_remove(website)
apply_style_values(env)
setup_header_options(env)
env.cr.commit()

modules = env["ir.module.module"].search(
    [("name", "in", ["theme_nextbiz", "website_blog"]), ("state", "=", "installed")]
)
print("Desinstalando:", sorted((modules | modules.downstream_dependencies()).mapped("name")))
modules.button_immediate_uninstall()
env.cr.commit()
print("Estado:", [(m.name, m.state) for m in env["ir.module.module"].search(
    [("name", "in", ["theme_nextbiz", "website_blog", "omc_website"])])])
