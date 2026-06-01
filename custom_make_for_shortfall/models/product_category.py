from odoo import models, fields
# Tambahkan import logging di atas
import logging
_logger = logging.getLogger(__name__)

class ProductCategory(models.Model):
    _inherit = 'product.category'

    is_make_for_shortfall = fields.Boolean(
        string="Create MO for Shortfall",
        help="If checked, products in this category will trigger the automatic creation of Manufacturing Orders if stock is insufficient upon Sales Order confirmation.")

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
        """Mengambil nilai setting dari company saat ini dan memberikannya ke setiap record."""
        config_level = self.env.company.shortfall_activation_level
        # =================== LOGGING BARU ===================
        _logger.info("COMPUTE for Product Categories: shortfall_config_level is '%s'", config_level)
        # ====================================================
        for category in self:
            category.shortfall_config_level = config_level