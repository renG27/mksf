# custom_make_for_shortfall/__manifest__.py
{
    'name': 'Make for Shortfall from Sales Order',
    'version': '16.0.1.1.0', # Naikkan versi
    'summary': 'Automatically create Manufacturing Orders for stock shortfalls upon SO confirmation.',
    'author': 'DPS-2025',
    'website': '',
    'category': 'Sales/Manufacturing',
    'depends': [
        'sale_management', 
        'mrp',
        'purchase_request',
    ],
    'data': [
        'security/ir.model.access.csv', 
        'views/job_order_view.xml',     
        'views/sale_order_view.xml',
        'views/mrp_production_view.xml',
        'views/product_category_view.xml',
        'views/product_template_view.xml',
        'views/res_config_settings_view.xml', 
        'views/stock_picking_view.xml',
        'views/purchase_request_view.xml',

    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}