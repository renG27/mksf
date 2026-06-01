from odoo import models, fields

class ResCompany(models.Model):
    _inherit = 'res.company'

    # Sederhanakan field ini, defaultnya akan dihandle oleh Odoo
    shortfall_activation_level = fields.Selection(
        [
            ('disabled', 'Disabled'),
            ('category', 'By Product Category'),
            ('product', 'By Product'),
            ('both', 'By Category and Product'),
        ],
        string="Shortfall Activation Level",
        default='disabled'
    )
    shortfall_location_policy = fields.Selection([
        ('whitelist', 'Hanya Lokasi Berikut (Whitelist)'),
        ('blacklist', 'Semua Lokasi Internal, Kecuali (Blacklist)')
    ], string="Kebijakan Radar Shortfall", default='blacklist')

    shortfall_location_ids = fields.Many2many(
        'stock.location',
        'company_shortfall_location_rel',
        'company_id', 'location_id',
        string="Daftar Lokasi Radar",
        domain="[('usage', 'in', ['internal', 'transit', 'production'])]"
    )

    enable_mto_shortfall_so = fields.Boolean(
            string="Enable Custom MTO Shortfall from SO",
            default=True
        )
