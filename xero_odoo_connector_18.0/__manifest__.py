{
    'name': 'Xero Connector',
    'version': '17.0.1.0.0',
    'summary': 'Seamless integration between Odoo and Xero Accounting',
    'description': """
Odoo - Xero Connector
=====================

This app provides seamless integration between **Odoo 18** and **Xero Accounting**.

Key Features:
-------------
- Connect Odoo with your Xero organization
- Import & Export Contacts
- Import & Export Products (Items)
- Import Accounts from Xero
- Import & Export Invoices
- Import & Export Payments
- Automatic sync logs with success/failure tracking

Perfect for businesses that use Xero for accounting and Odoo for ERP.
    """,
    'category': 'Accounting/Connector',
    'author': 'Vriddhi Jain',
    'license': 'LGPL-3',
    'depends': [
        'account',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/xero_views.xml',
    ],
    'images': [
        'static/description/icon_app_store.png',

    ],
    'icon': 'static/description/icon.png',      
    'application': True,
    'installable': True,
    'auto_install': False,
}
