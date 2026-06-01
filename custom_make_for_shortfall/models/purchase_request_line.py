from odoo import models, fields, api

class PurchaseRequestLine(models.Model):
    _inherit = 'purchase.request.line'

    # THE FINAL FIX: Revert to a simple, reliable related field.
    job_order_id = fields.Many2one(
        related='request_id.job_order_id',
        string="Job Order",
        store=True,
        readonly=True)