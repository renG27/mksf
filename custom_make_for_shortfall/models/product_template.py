from odoo import models, fields
import logging
_logger = logging.getLogger(__name__)

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    is_make_for_shortfall = fields.Boolean(
        string="Create MO for Shortfall",
        help="If checked, this product will trigger the automatic creation of a Manufacturing Order if stock is insufficient upon Sales Order confirmation. This overrides the category setting.")

    shortfall_config_level = fields.Selection(
        [
            ('disabled', 'Disabled'),
            ('category', 'By Product Category'),
            ('product', 'By Product'),
            ('both', 'By Category and Product'),
        ],
        string="Shortfall Config Level",
        compute='_compute_shortfall_config_level',
        help="Technical field to control the visibility of the checkbox above.")

    def _compute_shortfall_config_level(self):
        """
        Mengambil nilai setting dari company saat ini dan memberikannya ke setiap record.
        """
        # =================== PERBAIKAN DI SINI ===================
        # Menggunakan self.env.company agar konsisten dengan product.category
        config_level = self.env.company.shortfall_activation_level or 'disabled'
        _logger.info("COMPUTE for Products: Global shortfall_config_level is '%s'", config_level)
        # =======================================================
        for template in self:
            template.shortfall_config_level = config_level