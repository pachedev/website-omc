# -*- coding: utf-8 -*-
"""This site has no blog.

Its public routes answer 404 and stay out of the sitemap, also on databases
where website_blog is still installed (it used to come in with the theme).
"""
import werkzeug.exceptions

from odoo import http


class OmcNoBlog(http.Controller):

    @http.route(
        [
            "/blog",
            "/blog/<path:rest>",
            "/blogpost/<path:rest>",
        ],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def blog_disabled(self, **kwargs):
        raise werkzeug.exceptions.NotFound()
