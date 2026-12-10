from __future__ import annotations

from odoo import fields, models


class ResUsers(models.Model):
    """Add a per-user preference for the chatter position."""

    _inherit = 'res.users'
    _explanation = (
        'Users also choose where the chatter is shown in form views: at the side or at'
        ' the bottom.'
    )

    # ----------------------------------------------------------
    # Fields
    # ----------------------------------------------------------

    chatter_position = fields.Selection(
        selection=[
            ('side', 'Side'),
            ('bottom', 'Bottom'),
        ],
        string='Chatter Position',
        # Local: abajo por defecto (MuK trae 'side').
        default='bottom',
        required=True,
        user_writeable=True,
    )
