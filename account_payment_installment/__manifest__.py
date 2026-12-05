# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": "Account Payment Installments",
    "summary": "Installments, card data and interest on the payments of invoices",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "author": "KMEE, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/account-payment",
    "license": "AGPL-3",
    "development_status": "Beta",
    "maintainers": ["mileo"],
    "pre_init_hook": "pre_init_hook",
    "depends": ["account_payment", "payment_installment"],
    "data": [
        "security/ir.model.access.csv",
        "data/product_data.xml",
        "views/account_journal_views.xml",
        "views/account_payment_views.xml",
        "views/payment_installment_plan_views.xml",
        "views/payment_form_templates.xml",
        "wizards/account_payment_register_views.xml",
    ],
}
