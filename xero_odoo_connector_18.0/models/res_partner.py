from odoo import models, fields

class ResPartner(models.Model):
    _inherit = 'res.partner'

    xero_contact_id = fields.Char(string="Xero Contact ID")


class AccountMove(models.Model):
    _inherit = 'account.move'

    xero_invoice_id = fields.Char(string="Xero Invoice ID")

class AccountPayment(models.Model):
    _inherit = 'account.payment'

    xero_payment_id = fields.Char(string="Xero Payment ID")

class Products(models.Model):
    _inherit = 'product.template'

    xero_item_id = fields.Char(string="Xero Product ID")

class AccountAccount(models.Model):
    _inherit = 'account.account'

    xero_account_id = fields.Char(string="Xero Account ID")   

class AccountJournal(models.Model):
    _inherit = "account.journal"

    xero_account_code = fields.Char(string="Xero Account Code", help="Xero bank account code for payments")
