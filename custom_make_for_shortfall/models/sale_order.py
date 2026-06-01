# custom_make_for_shortfall/models/sale_order.py
from odoo import models, fields, api
import logging

_logger = logging.getLogger(__name__)

class SaleOrder(models.Model):
    _inherit = 'sale.order'

    production_ids = fields.One2many('mrp.production', 'sale_order_id', string='Manufacturing Orders')
    production_count = fields.Integer(string='Manufacturing Orders', compute='_compute_production_count')
    
    manufacturing_action = fields.Selection([
        ('create_new', 'Create New Job Order'),
        ('use_existing', 'Use Existing Job Order')
    ], string="Manufacturing Action", default='create_new', copy=False)
    
    job_order = fields.Char(string="Job Order", copy=False)
    job_order_id = fields.Many2one('job.order', string="Job Order", copy=False)

    @api.depends('production_ids')
    def _compute_production_count(self):
        for order in self:
            order.production_count = len(order.production_ids)

    def action_view_productions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Manufacturing Orders',
            'res_model': 'mrp.production',
            'view_mode': 'tree,form',
            'domain': [('id', 'in', self.production_ids.ids)],
            'context': {'default_sale_order_id': self.id}
        }

    def action_confirm(self):
        _logger.info("--- [START] Make for Shortfall process for SO: %s ---", self.name)
        
        # 1. Link Job Order if name is typed but ID is missing
        if self.manufacturing_action == 'create_new' and self.job_order and not self.job_order_id:
            job_order_rec = self.env['job.order'].search([('name', '=', self.job_order)], limit=1)
            
            if not job_order_rec:
                job_order_rec = self.env['job.order'].create({
                    'name': self.job_order,
                    'source_document': 'sale.order,%s' % self.id  
                })
            self.job_order_id = job_order_rec.id

        # 2. Standard Shortfall Logic
        product_stock_map = {
            line.product_id: line.product_id.free_qty
            for line in self.order_line if line.product_id.type == 'product'
        }
        activation_level = self.company_id.shortfall_activation_level
        
        if not activation_level or activation_level == 'disabled':
            _logger.info("Shortfall feature is disabled in settings. Skipping.")
            return super(SaleOrder, self).action_confirm()

        # 3. Call Super (Standard Odoo Confirm)
        res = super(SaleOrder, self).action_confirm()

        # 4. Check Loop for Shortfall
        for line in self.order_line:
            product = line.product_id
            is_feature_active = False
            if activation_level == 'category':
                is_feature_active = product.categ_id.is_make_for_shortfall
            elif activation_level == 'product':
                is_feature_active = product.is_make_for_shortfall
            elif activation_level == 'both':
                is_feature_active = product.is_make_for_shortfall or product.categ_id.is_make_for_shortfall

            if not is_feature_active:
                continue

            if product in product_stock_map:
                available_qty = product_stock_map[product]
                if line.product_uom_qty > available_qty:
                    shortfall_qty = line.product_uom_qty - available_qty
                    bom_dict = self.env['mrp.bom']._bom_find(line.product_id, company_id=self.company_id.id, bom_type='normal')
                    specific_bom = bom_dict.get(line.product_id)
                    
                    if not specific_bom:
                        continue
                        
                    production_vals = {
                        'product_id': line.product_id.id,
                        'product_uom_id': line.product_uom.id,
                        'product_qty': shortfall_qty,
                        'bom_id': specific_bom.id,
                        'origin': self.name,
                        'company_id': self.company_id.id,
                        'sale_order_id': self.id,
                        'job_order_id': self.job_order_id.id,
                        'picking_type_id': specific_bom.picking_type_id.id,
                    }
                    
                    # Create the MO
                    new_mo = self.env['mrp.production'].sudo().create(production_vals)
                    
                    if new_mo:
                        if hasattr(new_mo, 'action_sync_uom_bom'):
                            _logger.info("Syncing UoM for Shortfall MO: %s", new_mo.name)
                            new_mo.sudo().action_sync_uom_bom()
                        
                        # 🔥 THE INTERCEPTOR (SABOTASE CONFIRM) 🔥
                        # Baris new_mo.sudo().action_confirm() TELAH DIHAPUS.
                        # MO sengaja ditahan di status 'Draft'.
                        _logger.info("✅ MO %s diciptakan dan tertahan di DRAFT untuk direview oleh Production Planner.", new_mo.name)
                        
        _logger.info("--- [END] Make for Shortfall process for SO: %s ---", self.name)
        return res