# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import Command
from odoo.tests import JsonRpcException, tagged
from odoo.tools import mute_logger

from odoo.addons.account_payment.tests.common import AccountPaymentCommon
from odoo.addons.payment.tests.http_common import PaymentHttpCommon


@tagged("post_install", "-at_install")
class TestInvoicePortal(AccountPaymentCommon, PaymentHttpCommon):
    chart_template = "generic_coa"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        provider_class = type(cls.env["payment.provider"])
        compute_support = provider_class._compute_feature_support_fields

        def _compute_feature_support_fields(self):
            compute_support(self)
            self.filtered(lambda p: p.code == "none").update(
                {"support_installments": True}
            )

        cls.classPatch(
            provider_class,
            "_compute_feature_support_fields",
            _compute_feature_support_fields,
        )
        cls.provider.invalidate_recordset(["support_installments"])
        cls.interest_account = cls.env["account.account"].create(
            {"code": "701482", "name": "Interest", "account_type": "income_other"}
        )
        cls.plan = cls.env["payment.installment.plan"].create(
            {
                "name": "Up to 12x",
                "provider_ids": [Command.set(cls.provider.ids)],
                "payment_method_ids": [Command.set(cls.payment_method.ids)],
                "currency_id": cls.currency.id,
                "interest_account_id": cls.interest_account.id,
                "line_ids": [
                    Command.create({"installments": 3}),
                    Command.create(
                        {
                            "installments": 12,
                            "interest_percent": 10.0,
                            "interest_charged_by": "merchant",
                        }
                    ),
                ],
            }
        )
        cls.invoice = cls.init_invoice(
            "out_invoice",
            partner=cls.partner,
            amounts=[1200.0],
            taxes=cls.env["account.tax"],
            currency=cls.currency,
            post=True,
        )

    def _pay(self, amount=1200.0, **extra):
        invoice = self.invoice
        route_values = {
            "provider_id": self.provider.id,
            "payment_method_id": self.payment_method_id,
            "token_id": None,
            "amount": amount,
            "flow": "direct",
            "tokenization_requested": False,
            "landing_route": invoice.get_portal_url(),
            "access_token": invoice._portal_ensure_token(),
            **extra,
        }
        with mute_logger("odoo.addons.payment.models.payment_transaction"):
            processing_values = self._get_processing_values(
                tx_route=f"/invoice/transaction/{invoice.id}", **route_values
            )
        return self._get_tx(processing_values["reference"])

    def test_options_of_the_invoice(self):
        def options(amount, **documents):
            return [
                o["installments"]
                for o in self.provider._get_document_installment_options(
                    self.payment_method, amount, self.currency, **documents
                )
            ]

        self.assertEqual(options(1200.0, invoice_id=self.invoice.id), [1, 3, 12])
        self.assertEqual(options(600.0, invoice_id=self.invoice.id), [1, 3])
        self.assertEqual(options(1200.0), [1, 3])

    def test_paid_invoice_posts_the_interest(self):
        self.enable_post_process_patcher = False
        tx = self._pay(installments=12)
        self.assertEqual(tx.amount, 1320.0)
        self.assertEqual(tx.amount_charged, 1320.0)
        self.assertEqual(tx.installment_interest_charged_by, "merchant")
        self.assertEqual(tx.installment_interest_account_id, self.interest_account)
        tx._set_done()
        tx._post_process()
        payment = tx.payment_id
        self.assertEqual(payment.amount, 1320.0)
        self.assertEqual(self.invoice.amount_residual, 0.0)
        interest = payment.move_id.line_ids.filtered(
            lambda line: line.account_id == self.interest_account
        )
        self.assertEqual(interest.credit, 120.0)

    def test_interest_of_the_provider_on_top_of_the_one_of_the_company(self):
        """A provider that adds its own interest to what the payer pays (the
        total charged is above the amount): the invoice is settled by the amount
        of the transaction, the interest of the company goes to its account and
        what the provider charged is only recorded."""
        self.enable_post_process_patcher = False
        tx = self._pay(installments=12)
        self.assertEqual(tx.amount, 1320.0)
        tx.amount_charged = 1500.0
        tx._set_done()
        tx._post_process()
        payment = tx.payment_id
        self.assertEqual(payment.amount, 1320.0)
        self.assertEqual(payment.amount_charged, 1500.0)
        self.assertEqual(payment.installment_interest_charged_by, "merchant")
        self.assertEqual(self.invoice.amount_residual, 0.0)
        interest = payment.move_id.line_ids.filtered(
            lambda line: line.account_id == self.interest_account
        )
        self.assertEqual(interest.credit, 120.0)

    @mute_logger("odoo.http")
    def test_partial_payment_cannot_take_the_interest(self):
        with self.assertRaises(JsonRpcException):
            self._pay(amount=600.0, installments=12)
