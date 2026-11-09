# Copyright 2015 Tecnativa - Pedro M. Baeza
# Copyright 2016 Tecnativa - Carlos Dauden
# Copyright 2017 Tecnativa - David Vidal
# Copyright 2017 Tecnativa - Luis M. Ontalba
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.tests import Form

from odoo.addons.base.tests.common import BaseCommon


class TestPaymentReturn(BaseCommon):
    _test_user_groups = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.env["account.journal"].create(
            {"name": "Test Sales Journal", "code": "tVEN", "type": "sale"}
        )
        cls.account = cls.env["account.account"].create(
            {
                "name": "Test account",
                "code": "TEST",
                "account_type": "asset_receivable",
                "reconcile": True,
            }
        )
        cls.transfer_account = cls.env["account.account"].create(
            {
                "name": "Test transfer account",
                "code": "TESTTR",
                "account_type": "asset_current",
                "reconcile": True,
            }
        )
        cls.env.company.transfer_account_id = cls.transfer_account
        cls.partner_expense = cls.env["res.partner"].create({"name": "PE"})
        cls.bank_journal = cls.env["account.journal"].create(
            {
                "name": "Test Bank Journal",
                "code": "BANKTEST",
                "type": "bank",
                "default_expense_account_id": cls.account.id,
                "default_expense_partner_id": cls.partner_expense.id,
            }
        )
        cls.account_income = cls.env["account.account"].create(
            {
                "name": "Test income account",
                "code": "INCOME",
                "account_type": "income_other",
            }
        )
        cls.partner = cls.env["res.partner"].create({"name": "Test"})
        cls.invoice = cls.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "journal_id": cls.journal.id,
                "company_id": cls.env.user.company_id.id,
                "currency_id": cls.env.user.company_id.currency_id.id,
                "partner_id": cls.partner.id,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "account_id": cls.account_income.id,
                            "name": "Test line",
                            "price_unit": 50,
                            "quantity": 10,
                            "tax_ids": False,
                        },
                    )
                ],
            }
        )
        cls.reason = cls.env["payment.return.reason"].create(
            {"code": "RTEST", "name": "Reason Test"}
        )
        cls.invoice.action_post()
        cls.receivable_line = cls.invoice.line_ids.filtered(
            lambda x: x.account_id.account_type == "asset_receivable"
        )
        # Create payment from invoice
        cls.payment_register_model = cls.env["account.payment.register"]
        payment_register = Form(
            cls.payment_register_model.with_context(
                active_model="account.move", active_ids=cls.invoice.ids
            )
        )
        cls.payment = payment_register.save()._create_payments()
        cls.payment_move = cls.payment.move_id
        cls.payment_line = cls.payment_move.line_ids.filtered(
            lambda x: x.account_id.account_type == "asset_receivable"
        )
        # Create payment return
        cls.payment_return = cls.env["payment.return"].create(
            {
                "journal_id": cls.bank_journal.id,
                "line_ids": [
                    Command.create(
                        {
                            "partner_id": cls.partner.id,
                            "move_line_ids": [(6, 0, cls.payment_line.ids)],
                            "amount": cls.payment_line.credit,
                            "expense_account": cls.account.id,
                            "expense_amount": 10.0,
                            "expense_partner_id": cls.partner.id,
                        },
                    )
                ],
            }
        )

    def test_confirm_error(self):
        self.payment_return.line_ids[0].move_line_ids = False
        with self.assertRaises(UserError):
            self.payment_return.action_confirm()

    def test_onchange_move_line(self):
        record = self.env["payment.return.line"].new()
        record.move_line_ids = self.payment_line.ids
        record._onchange_move_line()
        self.assertEqual(record.amount, self.payment_line.credit)

    def test_payment_return(self):
        self.payment_return.action_cancel()  # No effect
        self.assertEqual(self.invoice.payment_state, "paid")
        self.assertEqual(self.payment_return.state, "cancelled")
        self.payment_return.action_draft()
        self.assertEqual(self.payment_return.state, "draft")
        self.payment_return.line_ids[0].expense_amount = 10.0
        self.payment_return.line_ids[0]._onchange_expense_amount()
        self.payment_return.action_confirm()
        self.assertEqual(self.payment_return.state, "done")
        self.assertEqual(self.payment_return.move_id.state, "posted")
        self.assertAlmostEqual(
            sum(self.payment_return.move_id.line_ids.mapped("debit")),
            sum(self.payment_return.move_id.line_ids.mapped("credit")),
        )
        self.assertEqual(self.invoice.payment_state, "not_paid")
        self.assertEqual(self.invoice.amount_residual, self.receivable_line.debit)
        self.assertEqual(
            sum(
                self.payment_return.move_id.line_ids.filtered(
                    lambda line: line.debit == 10.0
                ).mapped("debit")
            ),
            10.0,
        )
        self.assertFalse(self.receivable_line.reconciled)
        self.assertEqual(
            self.payment_return.line_ids[0].expense_account,
            self.bank_journal.default_expense_account_id,
        )
        self.assertEqual(
            self.payment_return.line_ids[0].expense_partner_id,
            self.bank_journal.default_expense_partner_id,
        )
        self.assertEqual(len(self.payment_return.move_id.line_ids), 4)
        with self.assertRaises(UserError):
            self.payment_return.unlink()
        self.payment_return.action_cancel()
        self.assertEqual(self.payment_return.state, "cancelled")
        self.assertEqual(self.invoice.payment_state, "paid")
        self.assertTrue(self.receivable_line.reconciled)
        self.payment_return.action_draft()
        self.assertEqual(self.payment_return.state, "draft")
        self.payment_return.unlink()

    def test_payment_partial_return(self):
        self.payment_return.line_ids[0].amount = 200.0
        self.assertEqual(self.invoice.payment_state, "paid")
        self.payment_return.action_confirm()
        self.assertEqual(self.invoice.payment_state, "partial")
        self.assertEqual(self.invoice.amount_residual, 200.0)
        self.assertFalse(self.receivable_line.reconciled)
        widget = self.invoice.invoice_payments_widget
        self.assertEqual(len(widget["content"]), 3)
        current_payment = [row for row in widget["content"] if not row.get("returned")]
        returned_payment = [row for row in widget["content"] if row.get("returned")]
        self.assertEqual(len(current_payment), 2)
        self.assertEqual(len(returned_payment), 1)
        self.assertEqual(returned_payment[0]["amount"], -200.0)
        self.assertIsInstance(returned_payment[0]["currency_id"], int)
        self.assertIsInstance(returned_payment[0]["partial_id"], int)
        self.assertTrue(
            self.env["account.partial.reconcile"]
            .browse(returned_payment[0]["partial_id"])
            .exists()
        )
        self.assertIsInstance(returned_payment[0]["amount_company_currency"], str)
        returned_history_payment = next(
            row
            for row in current_payment
            if row["partial_id"] == returned_payment[0]["partial_id"]
        )
        self.assertEqual(
            returned_history_payment["amount_company_currency"],
            returned_payment[0]["amount_company_currency"],
        )
        self.assertIn("exchange_info", widget)
        self.payment_return.action_cancel()
        self.assertEqual(self.invoice.payment_state, "paid")
        self.assertEqual(self.invoice.amount_residual, 0.0)
        self.assertTrue(self.receivable_line.reconciled)
        self.assertFalse(self.invoice.returned_payment)
        self.assertFalse(
            any(
                row.get("returned")
                for row in self.invoice.invoice_payments_widget["content"]
            )
        )

    def test_multiple_payments_keep_reconciled_and_returned_history(self):
        invoice = self.invoice.copy()
        invoice.action_post()

        payments = []
        for amount in (300.0, 200.0):
            payment_register = Form(
                self.env["account.payment.register"].with_context(
                    active_model="account.move", active_ids=invoice.ids
                )
            )
            payment_register.amount = amount
            payments.append(payment_register.save()._create_payments())

        returned_payment_line = payments[1].move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        payment_return = self.env["payment.return"].create(
            {
                "journal_id": self.bank_journal.id,
                "line_ids": [
                    Command.create(
                        {
                            "partner_id": self.partner.id,
                            "move_line_ids": [Command.set(returned_payment_line.ids)],
                            "amount": returned_payment_line.credit,
                        }
                    )
                ],
            }
        )
        payment_return.action_confirm()

        self.assertEqual(invoice.amount_residual, 200.0)
        widget = invoice.invoice_payments_widget
        self.assertEqual(len(widget["content"]), 3)
        self.assertEqual(sum(row["amount"] for row in widget["content"]), 300.0)
        self.assertEqual(
            len([row for row in widget["content"] if row.get("returned")]), 1
        )

    def test_foreign_currency_return_keeps_widget_currency_and_exchange_info(self):
        currency = self.env.ref("base.USD")
        if currency == self.env.company.currency_id:
            currency = self.env.ref("base.EUR")
        currency.active = True
        self.env["res.currency.rate"].create(
            [
                {
                    "name": date,
                    "rate": rate,
                    "currency_id": currency.id,
                    "company_id": self.env.company.id,
                }
                for date, rate in (("2025-01-01", 1.0), ("2026-01-01", 1.25))
            ]
        )
        invoice = self.invoice.copy(
            {"currency_id": currency.id, "invoice_date": "2025-06-01"}
        )
        invoice.action_post()
        payment_register = Form(
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=invoice.ids
            )
        )
        payment_register.payment_date = "2026-06-01"
        payment = payment_register.save()._create_payments()
        payment_line = payment.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        payment_return = self.env["payment.return"].create(
            {
                "journal_id": self.bank_journal.id,
                "date": "2026-06-01",
                "line_ids": [
                    Command.create(
                        {
                            "partner_id": self.partner.id,
                            "move_line_ids": [Command.set(payment_line.ids)],
                            "amount": payment_line.credit * 0.4,
                        }
                    )
                ],
            }
        )
        payment.move_id.write({"ref": False, "payment_reference": False})
        payment_return.line_ids.reference = invoice.name
        self.assertEqual(
            payment_return.line_ids._get_matching_move_lines(), payment_line
        )
        payment_return.action_confirm()

        self.assertAlmostEqual(invoice.amount_residual, 200.0)
        widget = invoice.invoice_payments_widget
        self.assertIn("exchange_info", widget)
        returned_row = next(row for row in widget["content"] if row.get("returned"))
        current_rows = [row for row in widget["content"] if not row.get("returned")]
        self.assertEqual(len(current_rows), 2)
        self.assertAlmostEqual(sum(row["amount"] for row in current_rows), 500.0)
        self.assertAlmostEqual(returned_row["amount"], -200.0)
        self.assertEqual(returned_row["currency_id"], currency.id)
        self.assertTrue(
            any(isinstance(row["amount_foreign_currency"], str) for row in current_rows)
        )
        self.assertTrue(widget["exchange_info"]["line_ids"])
        exchange_moves = (
            self.env["account.move.line"]
            .browse(widget["exchange_info"]["line_ids"])
            .move_id
        )
        self.assertFalse(
            {row["move_id"] for row in widget["content"]} & set(exchange_moves.ids)
        )
        payment_return.action_cancel()
        self.assertAlmostEqual(invoice.amount_residual, 0.0)
        self.assertFalse(invoice.returned_payment)

    def test_company_access_is_limited_to_active_companies(self):
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "Other company"})
        journal_b = self.env["account.journal"].create(
            {
                "name": "Other company bank",
                "code": "BANKB",
                "type": "bank",
                "company_id": company_b.id,
            }
        )
        payment_return_b = self.env["payment.return"].create(
            {"company_id": company_b.id, "journal_id": journal_b.id}
        )
        payment_return_line_b = self.env["payment.return.line"].create(
            {"return_id": payment_return_b.id}
        )
        accounting_user = self.env["res.users"].create(
            {
                "name": "Company A accountant",
                "login": "company-a-accountant",
                "company_id": company_a.id,
                "company_ids": [Command.set(company_a.ids)],
                "group_ids": [
                    Command.set([self.env.ref("account.group_account_invoice").id])
                ],
            }
        )
        context = {"allowed_company_ids": company_a.ids}

        visible_returns = (
            self.env["payment.return"]
            .with_user(accounting_user)
            .with_context(**context)
        )
        visible_return_lines = (
            self.env["payment.return.line"]
            .with_user(accounting_user)
            .with_context(**context)
        )
        self.assertNotIn(payment_return_b, visible_returns.search([]))
        self.assertNotIn(payment_return_line_b, visible_return_lines.search([]))

    def test_find_match_ref_from_invoice(self):
        self.payment_return.line_ids.write(
            {
                "partner_id": False,
                "move_line_ids": [(6, 0, [])],
                "amount": 0.0,
                "reference": self.invoice.name,
            }
        )
        self.payment_return.button_match()
        self.assertAlmostEqual(
            self.payment_return.line_ids[0].amount, self.payment_line.credit
        )
        self.assertEqual(self.payment_return.line_ids.move_line_ids, self.payment_line)

    def test_matching_searches_do_not_write(self):
        line = self.payment_return.line_ids
        line.write(
            {
                "partner_id": False,
                "move_line_ids": [Command.clear()],
                "amount": 0.0,
                "concept": False,
                "reference": self.invoice.name,
            }
        )
        self.assertEqual(line._get_matching_move_lines(), self.payment_line)
        self.payment_move.ref = "Unique payment reference"
        line.reference = self.payment_move.ref
        self.assertEqual(line._get_matching_move_lines(), self.payment_line)

        self.payment_move.payment_reference = "External bank reference"
        line.reference = self.payment_move.payment_reference
        self.assertEqual(line._get_matching_move_lines(), self.payment_line)

        self.payment_line.remove_move_reconcile()
        self.assertEqual(line._get_matching_move_lines(), self.payment_line)
        self.assertFalse(line.move_line_ids)
        self.assertFalse(line.partner_id)
        self.assertFalse(line.concept)
        self.assertEqual(line.amount, 0.0)

    def test_matching_falls_back_to_invoice_entry_and_line_names(self):
        line = self.payment_return.line_ids
        self.payment_move.write({"ref": False, "payment_reference": False})
        self.payment_line.name = "Name-only payment line"
        for reference in (
            self.invoice.name,
            self.payment_move.name,
            self.payment_line.name,
        ):
            with self.subTest(reference=reference):
                line.write(
                    {
                        "partner_id": False,
                        "move_line_ids": [Command.clear()],
                        "amount": 0.0,
                        "reference": reference,
                    }
                )
                self.payment_return.button_match()
                self.assertEqual(line.move_line_ids, self.payment_line)
                self.assertEqual(line.partner_id, self.partner)
                self.assertEqual(line.amount, self.payment_line.credit)

    def test_matching_grouped_payment_by_invoice_number(self):
        invoices = self.invoice.copy() | self.invoice.copy()
        invoices.action_post()
        register = Form(
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=invoices.ids
            )
        )
        register.group_payment = True
        payment = register.save()._create_payments()
        payment.move_id.write({"ref": "GROUP/001", "payment_reference": False})
        payment_line = payment.move_id.line_ids.filtered(
            lambda line: line.account_type == "asset_receivable"
        )
        line = self.payment_return.line_ids
        line.write({"move_line_ids": [Command.clear()], "reference": invoices[0].name})
        self.payment_return.button_match()
        self.assertEqual(line.move_line_ids, payment_line)

    def test_matching_invoice_paid_from_bank_statement(self):
        self.payment_line.remove_move_reconcile()
        self.payment_move.write({"ref": False, "payment_reference": False})
        statement_line = self.env["account.bank.statement.line"].create(
            {
                "journal_id": self.bank_journal.id,
                "partner_id": self.partner.id,
                "payment_ref": "Bank transfer without invoice number",
                "amount": 500.0,
                "counterpart_account_id": self.receivable_line.account_id.id,
            }
        )
        payment_line = statement_line.move_id.line_ids.filtered(
            lambda aml: aml.account_type == "asset_receivable"
        )
        (payment_line | self.receivable_line).reconcile()
        self.assertFalse(payment_line.payment_id)
        line = self.payment_return.line_ids
        line.write({"move_line_ids": [Command.clear()], "reference": self.invoice.name})
        self.payment_return.button_match()
        self.assertEqual(line.move_line_ids, payment_line)
        self.payment_return.action_confirm()
        self.assertEqual(self.invoice.amount_residual, 500.0)
        self.payment_return.action_cancel()
        self.assertEqual(self.invoice.amount_residual, 0.0)

    def test_matching_invoice_with_edited_payment_memo(self):
        self.payment_move.write({"ref": "Edited memo", "payment_reference": False})
        line = self.payment_return.line_ids
        line.write({"move_line_ids": [Command.clear()], "reference": self.invoice.name})
        self.payment_return.button_match()
        self.assertEqual(line.move_line_ids, self.payment_line)

    def test_matching_split_invoice_without_payment_reference_stays_pending(self):
        invoice = self.invoice.copy()
        invoice.action_post()
        payments = self.env["account.payment"]
        for amount in (300.0, 200.0):
            register = Form(
                self.env["account.payment.register"].with_context(
                    active_model="account.move", active_ids=invoice.ids
                )
            )
            register.amount = amount
            payments |= register.save()._create_payments()
        payments.move_id.write({"ref": False, "payment_reference": False})
        line = self.payment_return.line_ids
        line.write({"move_line_ids": [Command.clear()], "reference": invoice.name})
        self.assertEqual(len(line._get_matching_move_lines()), 2)
        self.payment_return.button_match()
        self.assertFalse(line.move_line_ids)

    def test_matching_imported_batch_keeps_ambiguous_and_unmatched_lines_pending(self):
        other_payment = self.payment.copy()
        other_payment.action_post()
        self.payment_move.ref = "Shared imported reference"
        other_payment.move_id.ref = "Shared imported reference"
        returned = self.env["payment.return"].create(
            {
                "journal_id": self.bank_journal.id,
                "state": "imported",
                "line_ids": [
                    Command.create({"reference": "Shared imported reference"}),
                    Command.create({"reference": self.payment_move.name}),
                    Command.create({"reference": "Unknown imported reference"}),
                ],
            }
        )
        returned.button_match()
        self.assertFalse(returned.line_ids[0].move_line_ids)
        self.assertEqual(returned.line_ids[1].move_line_ids, self.payment_line)
        self.assertFalse(returned.line_ids[2].move_line_ids)
        self.assertEqual(returned.state, "imported")

    def test_matching_missing_reference_does_not_find_unreferenced_payments(self):
        line = self.payment_return.line_ids
        line.reference = False
        self.payment_move.write({"ref": False, "payment_reference": False})
        self.assertFalse(line._get_matching_move_lines())

    def test_matching_fallbacks_respect_selected_partner(self):
        other_partner = self.env["res.partner"].create({"name": "Other customer"})
        line = self.payment_return.line_ids
        line.partner_id = other_partner
        for reference in (
            self.payment_move.ref,
            self.invoice.name,
            self.payment_line.name,
            self.payment_move.name,
        ):
            line.reference = reference
            self.assertFalse(line._get_matching_move_lines())

    def test_matching_reference_takes_priority_over_invoice(self):
        other_payment = self.payment.copy()
        other_payment.action_post()
        other_payment.move_id.write(
            {"ref": self.invoice.name, "payment_reference": False}
        )
        self.payment_move.write({"ref": "Original payment", "payment_reference": False})
        line = self.payment_return.line_ids
        line.reference = self.invoice.name
        with patch.object(
            type(self.invoice), "_get_all_reconciled_invoice_partials"
        ) as get_partials:
            candidates = line._get_matching_move_lines()
        self.assertEqual(candidates.move_id, other_payment.move_id)
        get_partials.assert_not_called()

    def test_matching_strategies_can_be_overridden(self):
        line = self.payment_return.line_ids
        with patch.object(
            type(line),
            "_get_matching_strategies",
            return_value=(line._get_matching_entry_lines_domain,),
        ):
            line.reference = self.invoice.name
            self.assertFalse(line._get_matching_move_lines())
            line.reference = self.payment_move.name
            self.assertEqual(line._get_matching_move_lines(), self.payment_line)

    def test_matching_invoice_excludes_credit_notes(self):
        self.payment_line.remove_move_reconcile()
        self.payment_move.write({"ref": False, "payment_reference": False})
        credit_note = self.invoice.copy({"move_type": "out_refund"})
        credit_note.invoice_line_ids.price_unit = 20.0
        credit_note.action_post()
        credit_line = credit_note.line_ids.filtered(
            lambda aml: aml.account_type == "asset_receivable"
        )
        (credit_line | self.receivable_line).reconcile()
        register = Form(
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=self.invoice.ids
            )
        )
        payment = register.save()._create_payments()
        payment.move_id.write({"ref": False, "payment_reference": False})
        payment_line = payment.move_id.line_ids.filtered(
            lambda aml: aml.account_type == "asset_receivable"
        )
        line = self.payment_return.line_ids
        line.reference = self.invoice.name
        self.assertEqual(payment_line.credit, 300.0)
        self.assertEqual(line._get_matching_move_lines(), payment_line)

    def test_matching_keeps_extension_assignments_and_checks_duplicates(self):
        line = self.payment_return.line_ids
        line.write(
            {"reference": str(self.payment.id), "partner_id": False, "amount": 0.0}
        )
        with patch.object(type(line), "_get_matching_move_lines") as get_candidates:
            line._find_match()
        get_candidates.assert_not_called()
        self.assertEqual(line.move_line_ids, self.payment_line)
        self.assertEqual(line.partner_id, self.partner)
        self.assertEqual(line.amount, self.payment_line.credit)
        pending = self.env["payment.return.line"].create(
            {"return_id": self.payment_return.id, "reference": self.payment_move.ref}
        )
        with self.assertRaises(ValidationError):
            (line | pending)._find_match()
        self.assertFalse(pending.move_line_ids)

    def test_matching_preserves_entered_amount_and_concept(self):
        line = self.payment_return.line_ids
        line.write(
            {
                "move_line_ids": [Command.clear()],
                "reference": self.invoice.name,
                "amount": 200.0,
                "concept": "Partial return entered manually",
            }
        )
        self.payment_return.button_match()
        self.assertEqual(line.move_line_ids, self.payment_line)
        self.assertEqual(line.amount, 200.0)
        self.assertEqual(line.concept, "Partial return entered manually")

    def test_matching_preserves_multiple_lines_assigned_by_an_extension(self):
        other_payment = self.payment.copy()
        other_payment.action_post()
        other_line = other_payment.move_id.line_ids.filtered(
            lambda aml: aml.account_type == "asset_receivable"
        )
        payment_lines = self.payment_line | other_line
        line = self.payment_return.line_ids
        line.write(
            {
                "move_line_ids": [Command.set(payment_lines.ids)],
                "partner_id": False,
                "amount": 0.0,
                "reference": str(self.payment.id),
            }
        )
        line._find_match()
        self.assertEqual(line.move_line_ids, payment_lines)
        self.assertEqual(line.partner_id, self.partner)
        self.assertEqual(line.amount, sum(payment_lines.mapped("credit")))

    def test_matching_split_payments_uses_unique_references(self):
        invoice = self.invoice.copy()
        invoice.action_post()
        payments = self.env["account.payment"]
        for amount in (300.0, 200.0):
            register = Form(
                self.env["account.payment.register"].with_context(
                    active_model="account.move", active_ids=invoice.ids
                )
            )
            register.amount = amount
            payments |= register.save()._create_payments()
        for index, payment in enumerate(payments):
            payment.move_id.write(
                {
                    "ref": f"{invoice.name}-{index}" if index else invoice.name,
                    "payment_reference": False,
                }
            )
        payment_lines = payments.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        payment_return = self.env["payment.return"].create(
            {
                "journal_id": self.bank_journal.id,
                "line_ids": [
                    Command.create(
                        {
                            "reference": payment_line.ref,
                            "amount": payment_line.credit,
                        }
                    )
                    for payment_line in payment_lines
                ],
            }
        )
        payment_return.button_match()
        for return_line, payment_line in zip(
            payment_return.line_ids, payment_lines, strict=True
        ):
            self.assertEqual(return_line.move_line_ids, payment_line)
            self.assertEqual(return_line.partner_id, self.partner)

        # A shared reference cannot identify which of its payments to return.
        for payment in payments:
            payment.move_id.ref = invoice.name
        payment_return.line_ids.write(
            {"move_line_ids": [Command.clear()], "reference": invoice.name}
        )
        payment_return.button_match()
        self.assertFalse(payment_return.line_ids.move_line_ids)

    def test_matching_excludes_other_company_payments(self):
        company = self.env["res.company"].create({"name": "Matching company B"})
        journal = self.env["account.journal"].create(
            {
                "name": "Matching journal B",
                "code": "MATCHB",
                "type": "general",
                "company_id": company.id,
            }
        )
        payment_return = self.env["payment.return"].create(
            {
                "company_id": company.id,
                "journal_id": journal.id,
                "line_ids": [Command.create({"reference": self.payment_move.ref})],
            }
        )
        for reference in (
            self.payment_move.ref,
            self.invoice.name,
            self.payment_move.name,
        ):
            payment_return.line_ids.reference = reference
            self.assertFalse(payment_return.line_ids._get_matching_move_lines())

    def test_matching_skips_validation_without_pending_lines(self):
        self.env["payment.return.line"].create(
            {
                "return_id": self.payment_return.id,
                "partner_id": self.partner.id,
                "move_line_ids": [Command.set(self.payment_line.ids)],
            }
        )
        self.assertFalse(self.payment_return._get_lines_to_match())
        with patch.object(
            type(self.payment_return), "_check_duplicate_move_line"
        ) as check_duplicates:
            self.payment_return.button_match()
        check_duplicates.assert_not_called()

    def test_matching_domain_supports_outgoing_payments(self):
        payable = self.env["account.account"].create(
            {
                "name": "Matching payable",
                "code": "MATCHPAY",
                "account_type": "liability_payable",
                "reconcile": True,
            }
        )
        payment_move = self.env["account.move"].create(
            {
                "journal_id": self.bank_journal.id,
                "ref": "Supplier payment reference",
                "payment_reference": "Supplier bank reference",
                "line_ids": [
                    Command.create(
                        {
                            "account_id": payable.id,
                            "partner_id": self.partner.id,
                            "debit": 500.0,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": self.bank_journal.default_account_id.id,
                            "credit": 500.0,
                        }
                    ),
                ],
            }
        )
        payment_move.action_post()
        payment_line = payment_move.line_ids.filtered(
            lambda aml: aml.account_id == payable
        )
        line = self.env["payment.return.line"].create(
            {
                "return_id": self.payment_return.id,
                "partner_id": self.partner.id,
                "reference": payment_move.ref,
            }
        )
        self.assertFalse(line._get_matching_move_lines())
        base_domain = type(line)._get_matching_move_lines_base_domain

        def outgoing_domain(return_line, **kwargs):
            return base_domain(
                return_line, amount_field="debit", account_type="liability_payable"
            )

        with patch.object(
            type(line), "_get_matching_move_lines_base_domain", outgoing_domain
        ):
            self.assertEqual(line._get_matching_move_lines(), payment_line)
            line.reference = payment_move.payment_reference
            self.assertEqual(line._get_matching_move_lines(), payment_line)
            line.reference = payment_move.name
            self.assertEqual(line._get_matching_move_lines(), payment_line)
        self.assertFalse(line.move_line_ids)

    def test_matching_common_domain_restricts_every_strategy(self):
        line = self.payment_return.line_ids
        base_domain = type(line)._get_matching_move_lines_base_domain

        def restricted_domain(return_line, **kwargs):
            return base_domain(return_line, **kwargs) & Domain(
                "id", "!=", self.payment_line.id
            )

        with patch.object(
            type(line), "_get_matching_move_lines_base_domain", restricted_domain
        ):
            for reference in (
                self.payment_move.ref,
                self.invoice.name,
                self.payment_line.name,
                self.payment_move.name,
            ):
                line.reference = reference
                self.assertFalse(line._get_matching_move_lines())

    def test_matching_respects_overridden_line_selection(self):
        line = self.payment_return.line_ids
        line.write(
            {
                "move_line_ids": [Command.clear()],
                "reference": False,
                "amount": 0.0,
                "partner_id": False,
            }
        )
        self.assertFalse(self.payment_return._get_lines_to_match())
        with (
            patch.object(
                type(self.payment_return), "_get_lines_to_match", return_value=line
            ),
            patch.object(
                type(line),
                "_get_matching_move_lines",
                return_value=self.payment_line,
            ),
        ):
            self.payment_return.button_match()
        self.assertEqual(line.move_line_ids, self.payment_line)
        self.assertEqual(line.partner_id, self.partner)
        self.assertEqual(line.partner_name, self.partner.name)
        self.assertEqual(line.amount, self.payment_line.credit)

    def test_matching_leaves_ambiguous_partners_pending_and_matches_other_lines(self):
        first_line = self.payment_return.line_ids
        first_line.write(
            {"move_line_ids": [Command.clear()], "reference": self.payment_move.name}
        )
        second_line = self.env["payment.return.line"].create(
            {
                "return_id": self.payment_return.id,
                "reference": "Shared reference across customers",
            }
        )
        another_partner = self.env["res.partner"].create({"name": "Another customer"})
        another_payment = self.payment.copy({"partner_id": another_partner.id})
        another_payment.action_post()
        (self.payment_move | another_payment.move_id).write(
            {"ref": second_line.reference, "payment_reference": False}
        )
        self.assertEqual(len(second_line._get_matching_move_lines()), 2)
        self.payment_return.button_match()
        self.assertEqual(first_line.move_line_ids, self.payment_line)
        self.assertFalse(second_line.move_line_ids)

    def test_find_match_payment_reference(self):
        self.payment_move.payment_reference = "test payment reference 001"
        self.payment_return.line_ids.update(
            {
                "partner_id": False,
                "move_line_ids": [Command.clear()],
                "amount": 0.0,
                "reference": self.payment_move.payment_reference,
            }
        )
        self.payment_return.button_match()
        self.assertEqual(
            self.payment_return.line_ids[0].partner_id.id,
            self.payment_line.partner_id.id,
        )

    def test_find_match_ref_checks_duplicates_before_writing(self):
        self.payment_move.ref = "TESTMOVEXX01"
        self.payment_return.write(
            {
                "line_ids": [
                    Command.create(
                        {
                            "partner_id": False,
                            "move_line_ids": [(6, 0, [])],
                            "amount": 0.0,
                            "reference": self.payment_move.ref,
                        },
                    )
                ]
            }
        )
        with self.assertRaises(ValidationError):
            self.payment_return.button_match()
        self.assertFalse(
            self.payment_return.line_ids.filtered("reference").move_line_ids
        )

    def test_matching_checks_duplicates_across_returns_before_writing(self):
        self.payment_return.line_ids.write(
            {
                "move_line_ids": [Command.clear()],
                "reference": self.payment_move.ref,
            }
        )
        other_return = self.env["payment.return"].create(
            {
                "journal_id": self.bank_journal.id,
                "line_ids": [Command.create({"reference": self.payment_move.ref})],
            }
        )
        returns = self.payment_return | other_return
        with self.assertRaisesRegex(
            ValidationError, "Payment reference must be unique"
        ):
            returns.button_match()
        self.assertFalse(returns.line_ids.move_line_ids)

    def test_duplicate_lines(self):
        line_vals = {
            "partner_id": self.partner.id,
            "move_line_ids": [(6, 0, self.payment_line.ids)],
            "amount": self.payment_line.credit,
        }
        with self.assertRaises(ValidationError):
            self.payment_return.line_ids = [(0, 0, line_vals)]
        self.payment_return.action_confirm()
        with self.assertRaises(ValidationError):
            self.payment_return = self.env["payment.return"].create(
                {"journal_id": self.bank_journal.id, "line_ids": [(0, 0, line_vals)]}
            )

    def test_payments_widget(self):
        widget_vals = self.invoice.invoice_payments_widget
        self.assertEqual(len(widget_vals["content"]), 1)
        self.payment_return.action_confirm()
        info = self.invoice.invoice_payments_widget
        self.assertEqual(len(info["content"]), 2)
        self.assertEqual(info["content"][1]["amount"], -500.0)
        self.invoice._compute_payments_widget_reconciled_info()
        self.assertEqual(self.invoice.invoice_payments_widget, info)

    def test_invoice_notification_uses_each_return_line(self):
        other_invoice = self.invoice.copy()
        other_invoice.action_post()
        register = Form(
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=other_invoice.ids
            )
        )
        other_payment = register.save()._create_payments()
        other_payment_line = other_payment.move_id.line_ids.filtered(
            lambda aml: aml.account_type == "asset_receivable"
        )
        first_line = self.payment_return.line_ids
        first_line.reference = "First return line"
        second_line = self.env["payment.return.line"].create(
            {
                "return_id": self.payment_return.id,
                "partner_id": self.partner.id,
                "move_line_ids": [Command.set(other_payment_line.ids)],
                "amount": other_payment_line.credit,
                "reference": "Second return line",
            }
        )
        original_prepare = type(first_line)._prepare_invoice_returned_vals

        def prepare_vals(return_line):
            return dict(original_prepare(return_line), ref=return_line.reference)

        with patch.object(
            type(first_line), "_prepare_invoice_returned_vals", prepare_vals
        ):
            self.payment_return.action_confirm()
        self.assertTrue(self.invoice.returned_payment)
        self.assertTrue(other_invoice.returned_payment)
        self.assertEqual(self.invoice.ref, first_line.reference)
        self.assertEqual(other_invoice.ref, second_line.reference)
        self.payment_return.action_cancel()
        self.assertFalse(self.invoice.returned_payment)
        self.assertFalse(other_invoice.returned_payment)
        self.assertTrue(self.receivable_line.reconciled)
        self.assertTrue(other_payment_line.reconciled)

    def test_invoice_notification_allows_empty_values(self):
        with patch.object(
            type(self.payment_return.line_ids),
            "_prepare_invoice_returned_vals",
            return_value={},
        ):
            self.invoice._payment_returned(self.payment_return.line_ids)
        self.assertFalse(self.invoice.returned_payment)

    def test_reason_search_display_name(self):
        line = self.payment_return.line_ids[0]
        line.reason_id = self.reason.id
        self.assertEqual(line.reason_id.name, "Reason Test")

    def test_compute_total(self):
        self.assertEqual(self.payment_return.total_amount, 500)
        self.payment_return.write(
            {
                "line_ids": [
                    Command.create(
                        {
                            "partner_id": self.partner.id,
                            "amount": 10.5,
                            "expense_account": self.account.id,
                            "expense_partner_id": self.partner.id,
                        },
                    )
                ]
            }
        )
        self.assertEqual(self.payment_return.total_amount, 510.5)
