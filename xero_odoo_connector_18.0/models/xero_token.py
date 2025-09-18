from odoo import models, fields

class XeroTokenHistory(models.Model):
    _name = "xero.token"
    _description = "Xero Token"

    config_id = fields.Many2one("xero.config", string="Config", ondelete="cascade")
    access_token = fields.Text("Access Token")
    refresh_token = fields.Text("Refresh Token")
    tenant_id = fields.Char("Tenant ID")
    created_on = fields.Datetime("Created On", default=fields.Datetime.now)
