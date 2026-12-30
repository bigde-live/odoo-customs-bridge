from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    customs_bridge_api_key = fields.Char(
        string="CustomsBridge API Key",
        config_parameter="bigde_customs_bridge.api_key",
        help="Bearer API key (cb_live_...) from CustomsBridge Studio.",
    )
    customs_bridge_endpoint_url = fields.Char(
        string="CustomsBridge Endpoint URL",
        config_parameter="bigde_customs_bridge.endpoint_url",
        default="https://customs.bigde.live",
    )
