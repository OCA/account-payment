# Copyright 2023 ForgeFlow S.L. <contact@forgeflow.com>
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from unittest.mock import patch

from odoo import Command, fields

from odoo.addons.base.tests.common import BaseCommon


class TestAccountCheckReport(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.partner = cls.env["res.partner"].create({"name": "Check Vendor"})
        cls.acc_payable = cls.env["account.account"].create(
            {
                "name": "Payable Test",
                "code": "ACR001",
                "account_type": "liability_payable",
                "reconcile": True,
            }
        )
        cls.acc_expense = cls.env["account.account"].create(
            {"name": "Expense Test", "code": "ACR002", "account_type": "expense"}
        )
        cls.partner.property_account_payable_id = cls.acc_payable
        cls.purchase_journal = cls.env["account.journal"].create(
            {
                "name": "Purchase Journal - Test",
                "type": "purchase",
                "code": "ACRP",
                "default_account_id": cls.acc_expense.id,
            }
        )
        cls.bank_journal = cls.env["account.journal"].create(
            {"name": "Bank Journal - Test", "type": "bank", "code": "ACRB"}
        )
        check_method = cls.env.ref(
            "account_check_printing.account_payment_method_check"
        )
        cls.check_method_line = (
            cls.bank_journal.outbound_payment_method_line_ids.filtered(
                lambda line: line.payment_method_id == check_method
            )[:1]
            or cls.env["account.payment.method.line"].create(
                {
                    "name": "Check",
                    "payment_method_id": check_method.id,
                    "journal_id": cls.bank_journal.id,
                }
            )
        )
        cls.bill = cls._create_bill(100.0)
        cls.payment = cls._register_payment(cls.bill, 60.0)
        cls.report = cls.env["report.account_check_report.check_report"]

    @classmethod
    def _create_bill(cls, price, move_type="in_invoice"):
        bill = cls.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": cls.partner.id,
                "journal_id": cls.purchase_journal.id,
                "invoice_date": fields.Date.today(),
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Test line",
                            "account_id": cls.acc_expense.id,
                            "quantity": 1.0,
                            "price_unit": price,
                            "tax_ids": [Command.clear()],
                        }
                    )
                ],
            }
        )
        bill.action_post()
        return bill

    @classmethod
    def _register_payment(cls, bills, amount):
        return (
            cls.env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=bills.ids)
            .create(
                {
                    "journal_id": cls.bank_journal.id,
                    "payment_method_line_id": cls.check_method_line.id,
                    "amount": amount,
                    "group_payment": True,
                }
            )
            ._create_payments()
        )

    def _create_payment(self, amount):
        payment = self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": self.partner.id,
                "amount": amount,
                "journal_id": self.bank_journal.id,
                "payment_method_line_id": self.check_method_line.id,
            }
        )
        payment.action_post()
        return payment

    def _payable_line(self, move):
        return move.line_ids.filtered(lambda line: line.account_id == self.acc_payable)

    def test_paid_lines_and_amounts(self):
        lines = self.report._get_paid_lines(self.payment)
        self.assertEqual(lines, [[self._payable_line(self.bill)]])
        self.assertAlmostEqual(
            self.report._get_total_amount(self.payment, lines[0]), 100
        )
        self.assertAlmostEqual(
            self.report._get_residual_amount(self.payment, lines[0]), 40
        )
        self.assertAlmostEqual(
            self.report._get_paid_amount_this_payment(self.payment, lines[0]), 60
        )

    def test_render_report(self):
        html = (
            self.env["ir.actions.report"]
            ._render_qweb_html(
                "account_check_report.action_report_check_report", self.payment.ids
            )[0]
            .decode()
        )
        self.assertIn("Check Report", html)
        self.assertIn(self.partner.name, html)
        self.assertIn(self.bill.name, html)

    def test_several_payments(self):
        """The amount paid is the one of the payment, and the bill is not
        repeated when several payments are involved."""
        bill = self._create_bill(2.99)
        bill2 = self._create_bill(2.99)
        payment = self._create_payment(1.0)
        payment2 = self._create_payment(4.0)
        # The first bill is paid by both payments, the second one partially
        # by the second payment.
        (
            self._payable_line(payment.move_id)
            + self._payable_line(payment2.move_id)
            + self._payable_line(bill)
        ).reconcile()
        (self._payable_line(payment2.move_id) + self._payable_line(bill2)).reconcile()
        lines = self.report._get_paid_lines(payment)
        self.assertEqual(lines, [[self._payable_line(bill)]])
        self.assertAlmostEqual(
            self.report._get_paid_amount_this_payment(payment, lines[0]), 1.0
        )
        self.assertAlmostEqual(self.report._get_residual_amount(payment, lines[0]), 0)
        self.assertAlmostEqual(self.report._get_total_amount(payment, lines[0]), 2.99)
        lines = self.report._get_paid_lines(payment2)
        self.assertEqual(
            {group[0] for group in lines},
            {self._payable_line(bill), self._payable_line(bill2)},
        )
        for group in lines:
            paid = self.report._get_paid_amount_this_payment(payment2, group)
            residual = self.report._get_residual_amount(payment2, group)
            if group[0].move_id == bill:
                self.assertAlmostEqual(paid, 1.99)
                self.assertAlmostEqual(residual, 0)
            else:
                self.assertAlmostEqual(paid, 2.01)
                self.assertAlmostEqual(residual, 0.98)

    def test_direct_refund(self):
        """A refund reconciled with a paid bill is shown on the report and
        in the bills of the payment."""
        bill = self._create_bill(100.0)
        refund = self._create_bill(30.0, move_type="in_refund")
        (self._payable_line(bill) + self._payable_line(refund)).reconcile()
        payment = self._register_payment(bill, 70.0)
        moves = {group[0].move_id for group in self.report._get_paid_lines(payment)}
        self.assertEqual(moves, {bill, refund})
        self.assertEqual(payment.reconciled_bill_ids, bill + refund)
        self.assertEqual(payment.reconciled_bills_count, 2)

    def test_payment_without_move(self):
        """Since 18.0, with the full accounting, a payment has no journal entry
        when its payment method has no outstanding account: the bills are
        taken from the payment."""
        self.check_method_line.payment_account_id = False
        bill = self._create_bill(100.0)
        with patch.object(
            type(self.env["account.move"]),
            "_get_invoice_in_payment_state",
            return_value="in_payment",
        ):
            payment = self._register_payment(bill, 60.0)
        self.assertFalse(payment.move_id)
        lines = self.report._get_paid_lines(payment)
        self.assertEqual(lines, [[self._payable_line(bill)]])
        self.assertAlmostEqual(self.report._get_total_amount(payment, lines[0]), 100)
        self.assertAlmostEqual(
            self.report._get_paid_amount_this_payment(payment, lines[0]), 60
        )
        self.assertAlmostEqual(self.report._get_residual_amount(payment, lines[0]), 40)
