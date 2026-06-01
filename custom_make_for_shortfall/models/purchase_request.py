# custom_make_for_shortfall/models/purchase_request.py
from odoo import models, fields

class PurchaseRequest(models.Model):
    _inherit = 'purchase.request'

    job_order_id = fields.Many2one('job.order', string="Job Order", copy=False, readonly=True)