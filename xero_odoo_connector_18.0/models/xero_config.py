from odoo import models, fields, api
import base64
import time
import logging
import requests
from odoo.exceptions import UserError
from datetime import datetime, timedelta
_logger = logging.getLogger(__name__)

class XeroConfig(models.Model):
    _name = 'xero.config'
    _description = 'Xero API Connector'


    name = fields.Char(default="Xero Config")
    client_id = fields.Char("Client ID")
    client_secret = fields.Char("Client Secret")
    redirect_uri = fields.Char("Redirect URI", default="/xero/callback")
    tenant_id = fields.Char("Xero Tenant ID")
    access_token = fields.Text("Access Token")
    refresh_token = fields.Text("Refresh Token")
    token_expires_at = fields.Float("Token Expires At (epoch)")
    last_sync = fields.Datetime("Last Sync")

    token_history_ids = fields.One2many("xero.token", "config_id", string="Tokens")


    contact_sync_ids = fields.One2many("xero.sync", "config_id", string="Contact Sync History", domain=[('sync_type','=','contact')])
    invoice_sync_ids = fields.One2many("xero.sync", "config_id", string="Invoice Sync History", domain=[('sync_type','=','invoice')])
    payment_sync_ids = fields.One2many("xero.sync", "config_id", string="Payment Sync History", domain=[('sync_type','=','payment')])
    product_sync_ids = fields.One2many("xero.sync", "config_id", string="Product Sync History", domain=[('sync_type','=','product')])
    account_sync_ids = fields.One2many("xero.sync", "config_id", string="Account Sync History", domain=[('sync_type','=','account')])

    contact_operation_type = fields.Selection([
        ('import', 'Import'),
        ('export', 'Export')
    ], string="Contacts Operation", default='import')

    invoice_operation_type = fields.Selection([
        ('import', 'Import'),
        ('export', 'Export')
    ], string="Invoices Operation", default='import')

    payment_operation_type = fields.Selection([
        ('import', 'Import'),
        ('export', 'Export')
    ], string="Payments Operation", default='import')

    product_operation_type = fields.Selection([
        ('import', 'Import'),
        ('export', 'Export')
    ], string="Products Operation", default='import')

    account_operation_type = fields.Selection([
        ('import', 'Import'),
        ('export', 'Export')
    ], string="Accounts Operation", default='import')

    def action_process_contacts(self):
        self.ensure_one()
        if self.contact_operation_type == 'export':
            return self.action_sync_contacts()
        return self.action_import_contacts()

    def action_process_invoices(self):
        self.ensure_one()
        if self.invoice_operation_type == 'export':
            return self.action_sync_invoices()
        return self.action_import_invoices()

    def action_process_payments(self):
        self.ensure_one()
        if self.payment_operation_type == 'export':
            return self.action_sync_payments()
        return self.action_import_payments()

    def action_process_products(self):
        self.ensure_one()
        if self.product_operation_type == 'export':
            return self.action_sync_products()
        return self.action_import_products()

    def action_process_accounts(self):
        self.ensure_one()
        return self.action_import_accounts()

    def _xero_auth_base(self):
        return {
            "authorize_url": "https://login.xero.com/identity/connect/authorize",
            "token_url": "https://identity.xero.com/connect/token",
            "api_base": "https://api.xero.com",
        }
                                 
    def build_consent_url(self, scopes=None):
        self.ensure_one()
        base = self._xero_auth_base()
        if scopes is None:
            scopes = "offline_access accounting.transactions accounting.contacts accounting.settings"
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self._callback_url(),
            "scope": scopes,
            "state": "odoo-xero",
        }
        from urllib.parse import urlencode
        return "{}?{}".format(base["authorize_url"], urlencode(params))

    def action_open_consent_url(self):
        self.ensure_one()
        url = self.build_consent_url()
        return {
            'type': 'ir.actions.act_url',
            'target': 'new',  
            'url': url,
        }
    def _callback_url(self):
        if self.redirect_uri and self.redirect_uri.startswith("http"):
            return self.redirect_uri
        base = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        return (base or '') + (self.redirect_uri or "/xero/callback")

    def exchange_code_for_token(self, code):
        self.ensure_one()
        urls = self._xero_auth_base()
        token_url = urls["token_url"]
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._callback_url(),
        }

        basic_auth = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()

        headers = {
            "Authorization": f"Basic {basic_auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        }

        resp = requests.post(token_url, data=data, headers=headers, timeout=30)

        if resp.status_code != 200:
            _logger.error("Xero token exchange failed: %s %s", resp.status_code, resp.text)
            raise UserError(("Failed to get token from Xero: %s") % resp.text)

        payload = resp.json()
        self._store_token(payload)
        _logger.info("Xero token exchange successful")

    def _store_token(self, payload):
        self.ensure_one()
        new_access_token = payload.get("access_token")
        new_refresh_token = payload.get("refresh_token")
        expires_in = payload.get("expires_in", 1800)
        token_expires_at = time.time() + int(expires_in) - 60

        self.write({
            "access_token": new_access_token,
            "refresh_token": new_refresh_token,
            "token_expires_at": token_expires_at,
        })
        self.env["xero.token"].create({
            "config_id": self.id,
            "access_token": new_access_token,
            "refresh_token": new_refresh_token,
            "tenant_id": self.tenant_id, 
        })
        self._get_tenant()
    def _get_tenant(self):
        if not self.access_token:
            return
        resp = requests.get("https://api.xero.com/connections", headers={
            "Authorization": "Bearer %s" % self.access_token,
            "Accept": "application/json",
        }, timeout=30)
        if resp.status_code == 200:
            conns = resp.json()
            if isinstance(conns, list) and len(conns) > 0:
                self.tenant_id = conns[0].get("tenantId")
        else:
            _logger.warning("Failed to fetch Xero connections: %s", resp.text)

    def refresh_access_token(self):
        self.ensure_one()
        if not self.refresh_token:
            raise UserError("No refresh token set. Reconnect to Xero.")
        urls = self._xero_auth_base()
        data = {
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
        }
        auth = (self.client_id, self.client_secret)
        resp = requests.post(urls["token_url"], data=data, auth=auth, timeout=30)
        if resp.status_code != 200:
            _logger.error("Xero token refresh failed: %s %s", resp.status_code, resp.text)
            raise UserError(("Failed refreshing Xero token: %s") % resp.text)
        payload = resp.json()
        self._store_token(payload)
        _logger.info("Xero token refreshed for config %s", self.id)
        return True

    @api.model
    def cron_refresh_tokens(self):
        for rec in self.search([]):
            try:
                if rec.refresh_token and (not rec.token_expires_at or rec.token_expires_at - time.time() < 3600):
                    rec.refresh_access_token()
            except Exception as e:
                _logger.exception("Error refreshing token for xero.config %s: %s", rec.id, str(e))


    def action_sync_contacts(self):
        self.ensure_one() 
        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json"
        }
        exported = 0
        failed = 0
        try:
            resp = requests.get("https://api.xero.com/api.xro/2.0/Contacts", headers=headers)
            resp.raise_for_status()
            xero_contacts = resp.json().get('Contacts', [])
        except Exception as e:
            raise UserError(f"Failed to fetch contacts from Xero: {str(e)}")

        for c in xero_contacts:
            existing = self.env['res.partner'].search([('xero_contact_id','=',c['ContactID'])], limit=1)
            if not existing:
                self.env['res.partner'].create({
                    'name': c.get('Name', 'Unnamed'),
                    'email': c.get('EmailAddress'),
                    'xero_contact_id': c['ContactID'],
                })
        new_contacts = self.env['res.partner'].search([('xero_contact_id','=',False)])
        for c in new_contacts:
            data = {
                "Name": c.name,
                "EmailAddress": c.email,
            }
            try:
                resp = requests.post("https://api.xero.com/api.xro/2.0/Contacts", headers=headers, json=data)
                resp.raise_for_status()
                xero_id = resp.json()['Contacts'][0]['ContactID']
                c.xero_contact_id = xero_id
                exported += 1
            except Exception as e:
                failed += 1
                continue

        msg = f"{exported} exported, {failed} failed"
        self._create_sync_log("contact", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True


    def _create_sync_log(self, sync_type, status, message):
        self.env['xero.sync'].create({
            'config_id': self.id,
            'sync_type': sync_type,
            'status': status,
            'sync_time': fields.Datetime.now(),
            'message': message,
        })

    def action_sync_invoices(self):
        self.ensure_one()
        
        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")
        
        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json",
            "Content-Type": "application/json"
        }
        exported, skipped, failed = 0, 0, 0
        try:
            resp = requests.get("https://api.xero.com/api.xro/2.0/Invoices", headers=headers)
            resp.raise_for_status()
            xero_invoices = resp.json().get('Invoices', [])
        except Exception as e:
            raise UserError(f"Failed to fetch invoices from Xero: {str(e)}")


        for inv in xero_invoices:
            existing = self.env['account.move'].search([('xero_invoice_id', '=', inv['InvoiceID'])], limit=1)
            if not existing:
                partner = self.env['res.partner'].search([('xero_contact_id', '=', inv['Contact']['ContactID'])], limit=1)
                self.env['account.move'].create({
                    'move_type': 'out_invoice' if inv['Type'] == 'ACCREC' else 'in_invoice',
                    'invoice_date': inv.get('DateString'),
                    'partner_id': partner.id if partner else False,
                    'xero_invoice_id': inv['InvoiceID'],
                    'invoice_line_ids': [(0, 0, {
                        'name': l.get('Description', 'Line'),
                        'quantity': l.get('Quantity', 1.0),
                        'price_unit': l.get('UnitAmount', 0.0),
                    }) for l in inv.get('LineItems', [])]
                })
        new_invoices = self.env['account.move'].search([('xero_invoice_id', '=', False)])
        for inv in new_invoices:
            if not inv.partner_id.xero_contact_id:
                _logger.warning("Skipping invoice %s: partner not linked to Xero", inv.id)
                skipped += 1
                continue


            invoice_date = inv.invoice_date.strftime("%Y-%m-%d") if inv.invoice_date else None
            due_date = inv.invoice_date_due.strftime("%Y-%m-%d") if inv.invoice_date_due else invoice_date


            line_items = []
            for line in inv.invoice_line_ids:
                code = line.account_id.code if line.account_id and line.account_id.code else "200"
                line_items.append({
                    "Description": line.name,
                    "Quantity": line.quantity,
                    "UnitAmount": line.price_unit,
                    "AccountCode": code
                })
            if inv.state == 'draft':
                xero_status = "DRAFT"
            else: 
                xero_status = "AUTHORISED"
            data = {
                "Type": "ACCREC" if inv.move_type == 'out_invoice' else "ACCPAY",
                "Contact": {"ContactID": inv.partner_id.xero_contact_id},
                "Date": invoice_date,
                "DueDate": due_date,
                "LineItems": line_items,
                "Status": xero_status 
            }

            _logger.info("Sending invoice %s to Xero: %s", inv.id, data)

            try:
                resp = requests.post("https://api.xero.com/api.xro/2.0/Invoices", headers=headers, json=data)
                resp.raise_for_status()
                xero_id = resp.json()['Invoices'][0]['InvoiceID']
                inv.xero_invoice_id = xero_id
                exported += 1
                _logger.info("Invoice %s exported successfully to Xero (ID: %s)", inv.id, xero_id)
            except Exception as e:
                failed += 1
                try:
                    error_msg = resp.json() if resp else str(e)
                except:
                    error_msg = str(e)
                _logger.error("Failed to export invoice %s: %s", inv.id, error_msg)
                continue
        
        msg = f"{exported} exported, {skipped} skipped, {failed} failed"
        self._create_sync_log("invoice", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True

                            
    def action_sync_payments(self):
        import logging, requests, json
        _logger = logging.getLogger(__name__)
        self.ensure_one()
        
        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")
        
        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json",
            "Content-Type": "application/json"
        }

        exported, skipped, failed = 0, 0, 0
        payments = self.env['account.payment'].search([('xero_payment_id', '=', False)])

        for pay in payments:
            if not pay.reconciled_invoice_ids:
                _logger.warning("Skipping payment %s: no linked invoices", pay.id)
                skipped += 1
                continue

            for inv in pay.reconciled_invoice_ids:
                if not inv.xero_invoice_id:
                    _logger.warning("Skipping payment %s: invoice %s not synced to Xero", pay.id, inv.id)
                    skipped += 1
                    continue

                try:
                    inv_resp = requests.get(
                        f"https://api.xero.com/api.xro/2.0/Invoices/{inv.xero_invoice_id}",
                        headers=headers,
                        timeout=30
                    )
                    inv_resp.raise_for_status()
                    inv_data = inv_resp.json().get("Invoices", [])[0]

                    if inv_data["Status"] == "DRAFT" and inv.state in ("posted", "paid"):
                        _logger.info("Authorising draft invoice %s in Xero", inv.id)
                        update_payload = {
                            "Invoices": [
                                {"InvoiceID": inv.xero_invoice_id, "Status": "AUTHORISED"}
                            ]
                        }
                        upd = requests.post(
                            "https://api.xero.com/api.xro/2.0/Invoices",
                            headers=headers,
                            data=json.dumps(update_payload),
                            timeout=30
                        )
                        upd.raise_for_status()
                        _logger.info("Invoice %s authorised in Xero", inv.id)

                    inv_resp = requests.get(
                        f"https://api.xero.com/api.xro/2.0/Invoices/{inv.xero_invoice_id}",
                        headers=headers,
                        timeout=30
                    )
                    inv_resp.raise_for_status()
                    inv_data = inv_resp.json().get("Invoices", [])[0]

                    if inv_data["Status"] != "AUTHORISED":
                        _logger.warning(
                            "Skipping payment %s: Invoice %s is still not AUTHORISED in Xero (status=%s)",
                            pay.id, inv.id, inv_data["Status"]
                        )
                        skipped += 1
                        continue

                    account_code = pay.journal_id.xero_account_code or "090"
                    payment_payload = {
                        "Payments": [
                            {
                                "Invoice": {"InvoiceID": inv.xero_invoice_id},
                                "Account": {"Code": account_code},
                                "Date": pay.date.strftime("%Y-%m-%d"),
                                "Amount": pay.amount
                            }
                        ]
                    }

                    resp = requests.post(
                        "https://api.xero.com/api.xro/2.0/Payments",
                        headers=headers,
                        data=json.dumps(payment_payload),
                        timeout=30
                    )
                    resp.raise_for_status()
                    resp_data = resp.json()
                    xero_pay_id = resp_data["Payments"][0].get("PaymentID")
                    pay.xero_payment_id = xero_pay_id
                    exported += 1
                    _logger.info("Payment %s synced to Xero with ID %s", pay.id, xero_pay_id)

                except Exception as e:
                    failed += 1
                    try:
                        error_msg = resp.json() if resp else str(e)
                    except:
                        error_msg = str(e)
                    _logger.error("Failed to export payment %s: %s", pay.id, error_msg)
                    continue


        msg = f"{exported} exported, {skipped} skipped, {failed} failed"
        self._create_sync_log("payment", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True


    def action_sync_products(self):
        import requests, logging
        _logger = logging.getLogger(__name__)
        self.ensure_one()

        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")

        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json",
            "Content-Type": "application/json"
        }

        exported, skipped, failed = 0, 0, 0
        products = self.env['product.template'].search([('xero_item_id', '=', False)])

        for prod in products:
            if not prod.name:
                _logger.warning("Skipping product %s: name is empty", prod.id)
                skipped += 1
                continue

            data = {
                "Code": prod.default_code or str(prod.id),
                "Name": prod.name,
                "Description": prod.description_sale or prod.name,
                "IsTrackedAsInventory": False,
                "IsSold": True,
                "SalesDetails": {
                    "UnitPrice": float(prod.list_price or 0.0),
                    "AccountCode": "200",
                    "TaxType": "OUTPUT"
                }
            }

            try:
                resp = requests.post(
                    "https://api.xero.com/api.xro/2.0/Items",
                    headers=headers,
                    json=data,
                    timeout=30
                )
                resp.raise_for_status()
                xero_item_id = resp.json()['Items'][0]['ItemID']
                prod.xero_item_id = xero_item_id
                exported += 1
                _logger.info("Product %s exported successfully to Xero with ID %s", prod.name, xero_item_id)
            except requests.exceptions.RequestException as e:
                failed += 1
                _logger.error(
                    "Failed to export product %s: %s | Response: %s",
                    prod.name, str(e), getattr(e.response, 'text', '')
                )
                continue


        msg = f"{exported} exported, {skipped} skipped, {failed} failed"
        self._create_sync_log("product", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True

                
    def action_import_contacts(self):
        self.ensure_one()
        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json"
        }

        url = "https://api.xero.com/api.xro/2.0/Contacts"
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            contacts = resp.json().get("Contacts", [])
        except Exception as e:
            self._create_sync_log("import", "failed", f"Failed to fetch contacts from Xero: {str(e)}")
            raise UserError(f"Failed to fetch contacts from Xero: {str(e)}")

        Partner = self.env['res.partner']
        imported, updated, failed = 0, 0, 0

        for xc in contacts:
            try:
                phone = (xc.get("Phones") or [{}])[0].get("PhoneNumber")
                address = (xc.get("Addresses") or [{}])[0]
                vals = {
                    "name": xc.get("Name") or f"{xc.get('FirstName', '')} {xc.get('LastName', '')}".strip(),
                    "email": xc.get("EmailAddress"),
                    "phone": phone,
                    "street": address.get("AddressLine1"),
                    "city": address.get("City"),
                    "xero_contact_id": xc.get("ContactID")
                }

                contact_id = xc.get("ContactID")
                partner = Partner.search([("xero_contact_id", "=", contact_id)], limit=1)
                if partner:
                    partner.write(vals)
                    updated += 1
                else:
                    Partner.create(vals)
                    imported += 1
            except Exception as e:
                failed += 1
                continue

        msg = f"{imported} imported, {updated} updated, {failed} failed"
        self._create_sync_log("import", "success" if failed == 0 else "failed", msg)

        self.last_sync = fields.Datetime.now()
        return True

    @staticmethod
    def parse_xero_date(xero_date):
        if not xero_date:
            return False
        try:
            timestamp = int(xero_date.strip('/Date()').split('+')[0])
            return datetime.utcfromtimestamp(timestamp / 1000).date().isoformat()
        except Exception:
            return False

    def action_import_accounts(self):
        import requests, logging
        _logger = logging.getLogger(__name__)
        self.ensure_one()

        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")

        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json"
        }

        url = "https://api.xero.com/api.xro/2.0/Accounts"

        try:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            accounts = resp.json().get("Accounts", [])
        except requests.exceptions.RequestException as e:
            raise UserError(f"Failed to fetch accounts from Xero: {str(e)}")

        Account = self.env['account.account']
        imported, skipped, failed = 0, 0, 0

        odoo_type_map = {
            "REVENUE": "income",
            "EXPENSE": "expense",
            "CURRENT": "asset_current",
            "FIXED": "asset_fixed",
            "LIABILITY": "liability_current",
            "EQUITY": "equity",
        }

        for xa in accounts:
            code = xa.get("Code")
            name = xa.get("Name")
            account_type = xa.get("Type")
            xero_account_id = xa.get("AccountID")

            if not code or not name:
                _logger.warning("Skipping account with missing code or name: %s", xa)
                skipped += 1
                continue

            internal_type = odoo_type_map.get(account_type, "expense")
            vals = {
                "name": name,
                "code": code,
                "account_type": internal_type,
                "xero_account_id": xero_account_id,
            }

            try:
                account = Account.search([('code', '=', code)], limit=1)
                if account:
                    account.write(vals)
                else:
                    Account.create(vals)
                imported += 1
                _logger.info("Account %s (%s) imported/updated successfully", name, code)
            except Exception as e:
                failed += 1
                _logger.error("Failed to import account %s (%s): %s", name, code, str(e))
                continue


        msg = f"{imported} imported, {skipped} skipped, {failed} failed"
        self._create_sync_log("account", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True



        
    def action_import_invoices(self):
        import logging, requests
        _logger = logging.getLogger(__name__)
        self.ensure_one()

        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")

        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json"
        }

        Invoice = self.env['account.move']
        Partner = self.env['res.partner']
        Account = self.env['account.account']

        imported, skipped, failed = 0, 0, 0
        page = 1

        while True:
            url = f"https://api.xero.com/api.xro/2.0/Invoices?page={page}"
            try:
                resp = requests.get(url, headers=headers, timeout=30)
                resp.raise_for_status()
                invoices = resp.json().get("Invoices", [])
            except requests.exceptions.RequestException as e:
                _logger.error("Failed to fetch invoices from Xero: %s", str(e))
                failed += 1
                break

            if not invoices:
                break  

            for xi in invoices:
                try:
                    contact_id = xi.get("Contact", {}).get("ContactID")
                    partner = Partner.search([('xero_contact_id', '=', contact_id)], limit=1)
                    if not partner:
                        partner_vals = {
                            "name": xi.get("Contact", {}).get("Name") or "Xero Partner",
                            "xero_contact_id": contact_id,
                        }
                        partner = Partner.create(partner_vals)
                        _logger.info("Created partner %s for invoice %s", partner.name, xi.get("InvoiceID"))

                    invoice = Invoice.search([('xero_invoice_id', '=', xi.get("InvoiceID"))], limit=1)

   
                    line_items = [(5, 0, 0)]
                    for line in xi.get("LineItems", []):
                        account_code = line.get("AccountCode") or "400000"
                        account = Account.search([('code', '=', account_code)], limit=1)
                        if not account:
                            account = Account.search([('account_type', '=', 'income')], limit=1)

                        line_items.append((0, 0, {
                            "name": line.get("Description") or line.get("ItemCode") or "Xero Line",
                            "quantity": line.get("Quantity", 1),
                            "price_unit": line.get("UnitAmount", 0.0),
                            "account_id": account.id if account else False,
                        }))

                    vals = {
                        "partner_id": partner.id,
                        "move_type": "out_invoice",
                        "invoice_date": self.parse_xero_date(xi.get("Date")),
                        "xero_invoice_id": xi.get("InvoiceID"),
                        "invoice_line_ids": line_items,
                    }

                    if invoice:
                        if invoice.state == "draft":
                            invoice.write(vals)
                            _logger.info("Updated draft invoice %s (%s)", invoice.name, invoice.id)
                            imported += 1
                        else:
                            _logger.info("Skipped posted invoice %s (%s)", invoice.name, invoice.id)
                            skipped += 1
                    else:
                        Invoice.create(vals)
                        _logger.info("Created invoice %s from Xero", xi.get("InvoiceID"))
                        imported += 1

                except Exception as e:
                    failed += 1
                    _logger.error("Failed to import invoice %s: %s", xi.get("InvoiceID"), str(e))
                    continue

            page += 1

        msg = f"{imported} imported, {skipped} skipped, {failed} failed"
        self._create_sync_log("invoice", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True


    def action_import_payments(self):
        import logging, requests
        _logger = logging.getLogger(__name__)
        self.ensure_one()

        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")

        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json"
        }

        url = "https://api.xero.com/api.xro/2.0/Payments"

        try:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            payments = resp.json().get("Payments", [])
        except requests.exceptions.RequestException as e:
            raise UserError(f"Failed to fetch payments from Xero: {str(e)}")

        Invoice = self.env['account.move']
        Payment = self.env['account.payment']
        Account = self.env['account.account']

        imported, skipped, failed = 0, 0, 0

        for xp in payments:
            xero_payment_id = xp.get("PaymentID")

            try:
                existing_payment = Payment.search([('xero_payment_id', '=', xero_payment_id)], limit=1)
                if existing_payment:
                    skipped += 1
                    _logger.info("Skipping existing payment %s", xero_payment_id)
                    continue

                invoice_id = xp.get("Invoice", {}).get("InvoiceID")
                invoice = Invoice.search([('xero_invoice_id', '=', invoice_id)], limit=1)
                if not invoice:
                    skipped += 1
                    _logger.warning("Skipping payment %s - invoice %s not found.", xero_payment_id, invoice_id)
                    continue

                account_code = xp.get("Account", {}).get("Code")
                account = Account.search([('code', '=', account_code)], limit=1)

                journal = self.env['account.journal'].search([('code', '=', 'BNK1')], limit=1)
                if not journal:
                    journal = self.env['account.journal'].search([], limit=1)  # fallback

                vals = {
                    "payment_type": "inbound" if invoice.move_type == "out_invoice" else "outbound",
                    "partner_id": invoice.partner_id.id,
                    "amount": xp.get("Amount", 0.0),
                    "date": self.parse_xero_date(xp.get("Date")),
                    "journal_id": journal.id,
                    "xero_payment_id": xero_payment_id,
                }

                payment = Payment.create(vals)
                payment.action_post()
                imported += 1
                _logger.info("Imported payment %s for invoice %s", xero_payment_id, invoice_id)

            except Exception as e:
                failed += 1
                _logger.error("Failed to import payment %s: %s", xero_payment_id, str(e))
                continue


        msg = f"{imported} imported, {skipped} skipped, {failed} failed"
        self._create_sync_log("payment", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True


    def action_import_products(self):
        import logging, requests
        _logger = logging.getLogger(__name__)
        self.ensure_one()

        if not self.access_token or not self.tenant_id:
            raise UserError("Please connect to Xero first.")

        self.refresh_access_token()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Xero-tenant-id": self.tenant_id,
            "Accept": "application/json"
        }

        url = "https://api.xero.com/api.xro/2.0/Items"

        try:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            items = resp.json().get("Items", [])
        except requests.exceptions.RequestException as e:
            raise UserError(f"Failed to fetch products from Xero: {str(e)}")

        Product = self.env['product.product']
        Category = self.env['product.category']
        Account = self.env['account.account']

        default_categ = Category.search([], limit=1) or Category.create({"name": "Xero Products"})

        imported, skipped, failed = 0, 0, 0

        for item in items:
            try:
                code = item.get("Code")
                name = item.get("Name") or code
                xero_item_id = item.get("ItemID")

                if not code or not name:
                    skipped += 1
                    _logger.warning("Skipping product with missing code or name: %s", xero_item_id)
                    continue

                product = Product.search([('xero_item_id', '=', xero_item_id)], limit=1)

                income_code = item.get("SalesDetails", {}).get("AccountCode")
                income_account = Account.search([('code', '=', income_code)], limit=1) if income_code else False

                expense_code = item.get("PurchaseDetails", {}).get("AccountCode")
                expense_account = Account.search([('code', '=', expense_code)], limit=1) if expense_code else False

                vals = {
                    "name": name,
                    "default_code": code,
                    "categ_id": default_categ.id,
                    "xero_item_id": xero_item_id,
                    "type": "product" if item.get("IsTrackedAsInventory") else "consu",
                    "list_price": item.get("SalesDetails", {}).get("UnitPrice", 0.0),
                    "standard_price": item.get("PurchaseDetails", {}).get("UnitPrice", 0.0),
                    "property_account_income_id": income_account.id if income_account else False,
                    "property_account_expense_id": expense_account.id if expense_account else False,
                }

                if product:
                    product.write(vals)
                    _logger.info("Updated product %s (%s)", name, xero_item_id)
                else:
                    Product.create(vals)
                    _logger.info("Created product %s (%s) from Xero", name, xero_item_id)

                imported += 1

            except Exception as e:
                failed += 1
                _logger.error("Failed to import product %s: %s", item.get("ItemID"), str(e))
                continue


        msg = f"{imported} imported, {skipped} skipped, {failed} failed"
        self._create_sync_log("product", "success" if failed == 0 else "failed", msg)
        self.last_sync = datetime.now()
        return True
