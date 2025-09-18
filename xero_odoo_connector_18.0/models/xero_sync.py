from odoo import models, api, fields, _
from datetime import datetime




class XeroSync(models.Model):
    _name = "xero.sync"
    _description = "Xero Sync Helpers"

    config_id = fields.Many2one("xero.config", string="Config", ondelete="cascade")
    name = fields.Char("Contact Name")
    sync_type = fields.Selection([
    ('invoice', 'Invoice'),
    ('payment', 'Payment'),
    ('product', 'Product'),
    ('account', 'Account'),
    ('contact', 'Contact'),   
], string="Type")
    status = fields.Selection([("success", "Success"), ("failed", "Failed")], string="Status")
    sync_time = fields.Datetime("Sync Time")
    message = fields.Text("Message")