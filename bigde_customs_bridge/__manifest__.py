{
    "name": "Customs XML & EDI Exporter (ASYCUDA, NCTS P5, CAMCIS)",
    "version": "19.0.1.1.0",
    "category": "Accounting/Localizations",
    "summary": "Thin-plugin exporter from Odoo 18/19/20 invoices and stock pickings to SIDUNEAWorld, CAMCIS/WCO v3, UNI-PASS, EU NCTS P5, CargoWise, and EDIFACT CUSDEC.",
    "description": "Adds CustomsBridge API Key settings and a deterministic Export Customs XML wizard on account.move and stock.picking, with live T1 Double-Duty Transit Shield.",
    "author": "BIGDE",
    "website": "https://customs.bigde.live",
    "live_test_url": "https://customs.bigde.live/",
    "license": "LGPL-3",
    "depends": ["base", "account", "stock"],
    "data": [
        "security/ir.model.access.csv",
        "views/res_config_settings_views.xml",
        "views/customs_export_wizard_views.xml",
        "views/account_move_views.xml",
        "views/stock_picking_views.xml",
    ],
    "images": [
        "static/description/banner.png",
    ],
    "installable": True,
    "application": True,
}
