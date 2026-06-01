# custom_make_for_shortfall/models/job_order_cost_line.py
from odoo import models, fields

class JobOrderCostLine(models.Model):
    _name = 'job.order.cost.line'
    _description = 'Job Order Cost Line'
    _order = 'sequence, id'

    job_order_id = fields.Many2one('job.order', string='Job Order', required=True, ondelete='cascade')
    sequence = fields.Integer(string='Sequence', default=10)
    
    product_id = fields.Many2one('product.product', string='Product')
    product_uom_id = fields.Many2one('uom.uom', string='Unit of Measure', related='product_id.uom_id')
    
    # --- MAPPING KOLOM KOMPARASI ---
    bom_qty = fields.Float(string='BoM Qty', digits='Product Unit of Measure')
    consumed_qty = fields.Float(string='Consumed Qty', digits='Product Unit of Measure')
    
    raw_product_cost = fields.Float(string='Raw Product Cost', digits='Product Price')
    real_cost = fields.Float(string='Real Cost', digits='Product Price')
    # -------------------------------
    
    level = fields.Integer(string='BoM Level')
    is_extra_item = fields.Boolean(string='Extra Item (Non-BoM)', default=False)