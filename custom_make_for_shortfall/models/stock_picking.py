from odoo import models, fields, api

class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    # SATU FIELD UNTUK SEMUA SPB (MANY2MANY)
    shortfall_spb_type_ids = fields.Many2many(
        'stock.picking.type',
        'stock_picking_type_shortfall_rel',
        'mrp_type_id', 'spb_type_id',
        string="Shortfall SPB Operations",
        domain="[('code', '=', 'internal'), ('company_id', '=', company_id)]",
        help="Pilih satu atau lebih Tipe SPB. Sistem otomatis mencocokkan SPB dengan Gudang Asal bahan baku. Jika tidak ada yang cocok, SPB urutan pertama akan menjadi default."
    )

class StockPicking(models.Model):
    _inherit = 'stock.picking'

    job_order_id = fields.Many2one(
        'job.order',
        string="Job Order",
    )

    # =========================================
    # AUTO FILL SAAT USER GANTI ORIGIN
    # =========================================
    @api.onchange('origin')
    def _onchange_origin_set_job(self):
        if not self.origin:
            return

        mo = self.env['mrp.production'].search([('name', '=', self.origin)], limit=1)
        if mo and mo.job_order_id:
            self.job_order_id = mo.job_order_id
            return

        so = self.env['sale.order'].search([('name', '=', self.origin)], limit=1)
        if so and so.job_order_id:
            self.job_order_id = so.job_order_id

    # =========================================
    # AUTO FILL SAAT RECORD DIBUAT
    # =========================================
    @api.model
    def create(self, vals):
        if not vals.get('job_order_id') and vals.get('origin'):
            mo = self.env['mrp.production'].search([('name', '=', vals['origin'])], limit=1)
            if mo and mo.job_order_id:
                vals['job_order_id'] = mo.job_order_id.id
            else:
                so = self.env['sale.order'].search([('name', '=', vals['origin'])], limit=1)
                if so and so.job_order_id:
                    vals['job_order_id'] = so.job_order_id.id

        return super().create(vals)