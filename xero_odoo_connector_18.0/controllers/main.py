from odoo import http
from odoo.http import request
import logging
import requests


_logger = logging.getLogger(__name__)

class XeroController(http.Controller):

    @http.route(['/xero/connect'], type='http', auth='user', methods=['GET'], website=False)
    def xero_connect(self, **kwargs):
        config = request.env['xero.config'].sudo().search([], limit=1)
        if not config:
            config = request.env['xero.config'].sudo().create({})
        url = config.build_consent_url()
        return request.redirect(url)

    @http.route(['/xero/callback'], type='http', auth='user', methods=['GET'], csrf=False)
    def xero_callback(self, **kwargs):
        code = kwargs.get('code')
        error = kwargs.get('error')
        if error:
            return "Xero authorization error: %s" % error
        if not code:
            return "No code returned from Xero"
        config = request.env['xero.config'].sudo().search([], limit=1)
        _logger.info("-----------------------------------------------Client ID: %s, Client Secret: %s",
                 config.client_id, config.client_secret)
        if not config:
            return "No Xero config found, create one in settings"
        try:
            config.exchange_code_for_token(code)
        except Exception as e:
            _logger.exception("Error exchanging Xero code: %s", e)
            return "Failed to connect to Xero: %s" % str(e)
        return request.redirect("/web") 
