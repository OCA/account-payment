# Copyright 2017-2021 Creu Blanca <https://creublanca.es/>
# Copyright (C) 2024 Tecnativa <https://tecnativa.com>
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).
from odoo import Command
from odoo.tests import Form, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("post_install", "-at_install")
class TestSessionPayInvoice(BaseCommon):
    _test_user_groups = ("base.group_user", "account.group_account_user")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls.env.company.chart_template:
            # Load a CoA if there's none in current company
            coa = cls.env.ref("l10n_generic_coa.configurable_chart_template", False)
            if not coa:
                # Load the first available CoA
                coa = cls.env["account.chart.template"].search(
                    [("visible", "=", True)], limit=1
                )
            coa.try_loading(company=cls.env.company, install_demo=False)
        cls.AccountMove = cls.env["account.move"]
        cls.company = cls.env.ref("base.main_company")
        partner = cls.env["res.partner"].create({"name": "Test Partner"})
        cls.product = cls.env["product.product"].create({"name": "Test Product"})
        cls.invoice_out = cls.AccountMove.create(
            {
                "company_id": cls.company.id,
                "partner_id": partner.id,
                "date": "2016-03-12",
                "move_type": "out_invoice",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": cls.product.id,
                            "name": "Producto de prueba",
                            "quantity": 1.0,
                            "price_unit": 100.0,
                            "tax_ids": [],
                        },
                    )
                ],
            }
        )
        cls.invoice_out.action_post()
        cls.invoice_out.name = "2999/99999"
        cls.invoice_in = cls.AccountMove.create(
            {
                "partner_id": partner.id,
                "company_id": cls.company.id,
                "move_type": "in_invoice",
                "date": "2016-03-12",
                "invoice_date": "2016-03-12",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": cls.product.id,
                            "name": "Producto de prueba",
                            "quantity": 1.0,
                            "price_unit": 100.0,
                            "tax_ids": [],
                        },
                    )
                ],
            }
        )
        cls.invoice_in.action_post()
        cls.invoice_in.name = "2999/99999"
        # Since 19.0 charts of accounts no longer create a cash journal
        cls.journal = cls.env["account.journal"].search(
            [("company_id", "=", cls.company.id), ("type", "=", "cash")], limit=1
        ) or cls.env["account.journal"].create(
            {
                "name": "Cash",
                "type": "cash",
                "code": "TCSH",
                "company_id": cls.company.id,
            }
        )

    def test_bank_statement(self):
        invoice_in_obj = self.env["cash.pay.invoice"].with_context(
            active_ids=self.journal.ids, active_model=self.journal._name
        )
        with Form(invoice_in_obj) as in_invoice:
            in_invoice.invoice_type = "vendor"
            in_invoice.invoice_id = self.invoice_in
            self.assertEqual(-100, in_invoice.amount)
            self.assertEqual(in_invoice.journal_id, self.journal)
        invoice_in_obj.browse(in_invoice.id).action_pay_invoice()

        invoice_out_obj = self.env["cash.pay.invoice"].with_context(
            active_ids=self.journal.ids, active_model=self.journal._name
        )
        with Form(invoice_out_obj) as out_invoice:
            out_invoice.invoice_type = "customer"
            out_invoice.invoice_id = self.invoice_out
            self.assertEqual(100, out_invoice.amount)
            self.assertEqual(in_invoice.journal_id, self.journal)
        invoice_out_obj.browse(out_invoice.id).action_pay_invoice()
        inv_lines = self.invoice_in.line_ids.filtered(
            lambda line: (
                line.account_id.account_type
                in ("asset_receivable", "liability_payable")
            )
        )
        inv_lines |= self.invoice_out.line_ids.filtered(
            lambda line: (
                line.account_id.account_type
                in ("asset_receivable", "liability_payable")
            )
        )
        self.assertEqual(self.invoice_out.amount_residual, 0.0)
        self.assertEqual(self.invoice_in.amount_residual, 0.0)
