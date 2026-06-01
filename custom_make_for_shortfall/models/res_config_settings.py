from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # Ubah field ini agar terhubung langsung ke field di company
    # Hapus config_parameter dan gunakan related
    shortfall_activation_level = fields.Selection(
        related='company_id.shortfall_activation_level',
        readonly=False
    )
    shortfall_location_policy = fields.Selection(
        related='company_id.shortfall_location_policy',
        readonly=False
    )
    shortfall_location_ids = fields.Many2many(
        related='company_id.shortfall_location_ids',
        readonly=False
    )

    enable_mto_shortfall_so = fields.Boolean(
            related='company_id.enable_mto_shortfall_so',
            readonly=False,
            string="Trigger Shortfall Radar for MO from Sales Order"
        )
