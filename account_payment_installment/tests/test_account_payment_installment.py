# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from ..hooks import pre_init_hook


@tagged("post_install", "-at_install")
class TestAccountPaymentInstallment(AccountTestInvoicingCommon):
    chart_template = "generic_coa"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.company_data["default_journal_bank"]
        cls.other_company_data = cls.setup_other_company()
        cls.foreign_currency = cls.setup_other_currency("EUR")
        cls.plan = cls.env["payment.installment.plan"].create(
            {
                "name": "Card terminal",
                "journal_ids": [Command.set(cls.journal.ids)],
                "currency_id": cls.env.company.currency_id.id,
                "min_installment_amount": 50.0,
                "line_ids": [
                    Command.create({"installments": 3}),
                    Command.create(
                        {
                            "installments": 6,
                            "interest_percent": 5.0,
                            "interest_bearer": "company",
                        }
                    ),
                    Command.create({"installments": 10, "interest_percent": 8.0}),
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
        cls.interest_account = cls.env["account.account"].create(
            {"code": "701481", "name": "Interest", "account_type": "income_other"}
        )
        cls.invoice = cls.init_invoice(
            "out_invoice", amounts=[1200.0], taxes=cls.env["account.tax"], post=True
        )

    def _line(self, installments):
        return self.plan.line_ids.filtered(lambda x: x.installments == installments)

    def _wizard(self, invoice=None, **values):
        invoice = invoice or self.invoice
        return (
            self.env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=invoice.ids)
            .create({"journal_id": self.journal.id, **values})
        )

    def test_plan_of_the_journal(self):
        self.assertEqual(self.journal._get_installment_plan(), self.plan)
        self.assertEqual(self._wizard().installment_plan_id, self.plan)
        other = self.company_data["default_journal_cash"]
        self.assertFalse(other._get_installment_plan())

    def test_payment_in_a_single_installment(self):
        payment = self._wizard(acquirer_reference="123456")._create_payments()
        self.assertEqual(payment.installments, 1)
        self.assertEqual(payment.acquirer_reference, "123456")
        self.assertEqual(self.invoice.amount_residual, 0.0)

    def test_payment_in_installments_keeps_the_card_data(self):
        payment = self._wizard(
            installment_plan_line_id=self._line(3).id,
            acquirer_reference="123456",
            authorization_code="A1B2C3",
        )._create_payments()
        self.assertEqual(payment.amount, 1200.0)
        self.assertEqual(payment.installments, 3)
        self.assertEqual(payment.installment_amount, 400.0)
        self.assertFalse(payment.installment_interest_amount)
        self.assertEqual(payment.amount_charged, 1200.0)
        self.assertEqual(payment.acquirer_reference, "123456")
        self.assertEqual(payment.authorization_code, "A1B2C3")
        self.assertEqual(self.invoice.amount_residual, 0.0)

    def test_interest_of_the_issuer_does_not_change_the_payment(self):
        payment = self._wizard(
            installment_plan_line_id=self._line(10).id
        )._create_payments()
        self.assertEqual(payment.amount, 1200.0)
        self.assertEqual(payment.installment_interest_amount, 96.0)
        self.assertEqual(payment.installment_interest_bearer, "customer")
        self.assertEqual(payment.amount_charged, 1296.0)
        self.assertEqual(payment.installment_amount, 129.6)
        self.assertEqual(self.invoice.amount_residual, 0.0)

    def test_interest_borne_by_the_company(self):
        payment = self._wizard(
            installment_plan_line_id=self._line(6).id
        )._create_payments()
        self.assertEqual(payment.installment_interest_bearer, "company")
        self.assertEqual(payment.installment_interest_amount, 60.0)
        self.assertEqual(payment.amount_charged, 1200.0)
        self.assertEqual(payment.installment_amount, 200.0)

    def test_minimum_installment_amount(self):
        invoice = self.init_invoice(
            "out_invoice", amounts=[120.0], taxes=self.env["account.tax"], post=True
        )
        with self.assertRaises(UserError):
            self._wizard(
                invoice=invoice, installment_plan_line_id=self._line(3).id
            )._create_payments()

    def test_changing_the_journal_drops_the_option(self):
        wizard = self._wizard(installment_plan_line_id=self._line(3).id)
        wizard.journal_id = self.company_data["default_journal_cash"]
        self.assertFalse(wizard.installment_plan_id)
        self.assertFalse(wizard.installment_plan_line_id)

    def test_interest_charged_by_the_company_goes_to_the_interest_account(self):
        with self.assertRaises(UserError):
            self._wizard(installment_plan_line_id=self._line(12).id)._create_payments()
        self.plan.interest_account_id = self.interest_account
        payment = self._wizard(
            installment_plan_line_id=self._line(12).id
        )._create_payments()
        self.assertEqual(payment.amount, 1320.0)
        self.assertEqual(payment.amount_charged, 1320.0)
        self.assertEqual(payment.installment_amount, 110.0)
        self.assertEqual(payment.installment_interest_charged_by, "merchant")
        self.assertEqual(self.invoice.amount_residual, 0.0)
        interest = payment.move_id.line_ids.filtered(
            lambda line: line.account_id == self.interest_account
        )
        self.assertEqual(interest.credit, 120.0)

    def test_pending_payments_account_is_needed_to_post_the_interest(self):
        self.plan.interest_account_id = self.interest_account
        wizard = self._wizard(installment_plan_line_id=self._line(12).id)
        line = wizard.payment_method_line_id
        self.assertTrue(wizard._can_take_installment_surcharge())
        line.payment_account_id = False
        account_move_class = type(self.env["account.move"])
        with patch.object(
            account_move_class, "_get_invoice_in_payment_state", return_value="paid"
        ):
            # The Community edition sets the account when the payment is created.
            self.assertTrue(wizard._can_take_installment_surcharge())
        with patch.object(
            account_move_class,
            "_get_invoice_in_payment_state",
            return_value="in_payment",
        ):
            self.assertFalse(wizard._can_take_installment_surcharge())
            with self.assertRaises(UserError):
                wizard._create_payments()
        self.assertFalse(self.env["account.payment.method.line"]._can_post_interest())

    def test_whole_invoice_is_compared_in_the_currency_of_the_payment(self):
        self.plan.interest_account_id = self.interest_account
        foreign = self.foreign_currency
        wizard = self._wizard(currency_id=foreign.id)
        self.assertEqual(wizard.currency_id, foreign)
        self.assertTrue(wizard._can_take_installment_surcharge())
        wizard.amount = wizard.amount / 2
        self.assertFalse(wizard._can_take_installment_surcharge())

    def test_plan_of_a_company_has_its_own_journals_and_account(self):
        other = self.other_company_data["company"]
        with self.assertRaises(ValidationError):
            self.plan.company_id = other
        plan = self.plan.copy({"company_id": other.id, "journal_ids": False})
        with self.assertRaises(ValidationError):
            plan.interest_account_id = self.interest_account
        plan.interest_account_id = self.other_company_data["default_account_revenue"]
        self.assertTrue(plan._get_interest_account(other))

    def test_plan_without_company_serves_the_company_of_the_account(self):
        self.plan.interest_account_id = self.interest_account
        self.assertTrue(self.plan._get_interest_account(self.env.company))
        other = self.other_company_data["company"]
        self.assertFalse(self.plan._get_interest_account(other))

    def test_accounting_readonly_user_reads_the_plan(self):
        user = self.env["res.users"].create(
            {
                "name": "Readonly",
                "login": "installment_readonly",
                "groups_id": [
                    Command.set(
                        [
                            self.env.ref("base.group_user").id,
                            self.env.ref("account.group_account_readonly").id,
                        ]
                    )
                ],
            }
        )
        plan = self.plan.with_user(user)
        self.assertEqual(plan.line_ids[:1].installments, 3)
        self.assertEqual(plan.journal_ids, self.journal)
        with self.assertRaises(AccessError):
            plan.name = "Changed"

    def test_pre_init_hook_fills_the_columns_of_the_payments(self):
        payment = self._wizard()._create_payments()
        self.env.flush_all()
        cr = self.env.cr
        cr.execute("ALTER TABLE account_payment DROP COLUMN amount_charged")
        cr.execute("ALTER TABLE account_payment DROP COLUMN installment_amount")
        cr.execute("ALTER TABLE account_payment DROP COLUMN installments")
        pre_init_hook(self.env)
        self.env.invalidate_all()
        cr.execute(
            "SELECT installments, amount_charged, installment_amount "
            "FROM account_payment WHERE id = %s",
            (payment.id,),
        )
        self.assertEqual(cr.fetchone(), (1, 1200.0, 1200.0))
        pre_init_hook(self.env)
