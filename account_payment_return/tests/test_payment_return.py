# Copyright 2015 Tecnativa - Pedro M. Baeza
# Copyright 2016 Tecnativa - Carlos Dauden
# Copyright 2017 Tecnativa - David Vidal
# Copyright 2017 Tecnativa - Luis M. Ontalba
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form

from .common import PaymentReturnCommon


class TestPaymentReturn(PaymentReturnCommon):
    def test_01_complete_return_and_cancellation(self):
        returned = self.payment_return
        returned.line_ids.move_line_ids = False
        with self.assertRaises(UserError):
            returned.action_confirm()
        self.assertFalse(returned.move_id)

        # Select the payment and reason as an accountant would on a manual return.
        reasons = self.env["payment.return.reason"]
        self.assertIn(self.reason, reasons.search([("display_name", "ilike", "RTEST")]))
        self.assertIn(
            self.reason, reasons.search([("display_name", "ilike", "Reason Test")])
        )
        self.assertNotIn(
            self.reason, reasons.search([("display_name", "not ilike", "RTEST")])
        )
        with Form(returned) as form, form.line_ids.edit(0) as line:
            line.move_line_ids.add(self.payment_line)
            line.reason_id = self.reason
            line.expense_amount = 15.0
        self.assertEqual(returned.total_amount, 500.0)
        self.assertEqual(
            returned.line_ids.reason_id.display_name, "[RTEST] Reason Test"
        )
        self.assertEqual(
            returned.line_ids.expense_account,
            self.bank_journal.default_expense_account_id,
        )
        self.assertEqual(
            returned.line_ids.expense_partner_id,
            self.bank_journal.default_expense_partner_id,
        )
        returned.action_confirm()
        self.assertEqual(returned.state, "done")
        self.assertEqual(returned.move_id.state, "posted")
        self.assertAlmostEqual(sum(returned.move_id.line_ids.mapped("balance")), 0.0)
        self.assertEqual(len(returned.move_id.line_ids), 4)
        self.assertEqual(
            sum(
                returned.move_id.line_ids.filtered(
                    lambda line: line.debit == 15.0
                ).mapped("debit")
            ),
            15.0,
        )
        self.assertEqual(self.invoice.amount_residual, 500.0)
        self.assertEqual(self.invoice.payment_state, "not_paid")
        self.assertTrue(self.invoice.returned_payment)
        history = self.invoice.invoice_payments_widget["content"]
        self.assertEqual(sorted(row["amount"] for row in history), [-500.0, 500.0])
        with self.assertRaises(UserError):
            returned.unlink()
        returned.action_cancel()
        self.assertEqual(returned.state, "cancelled")
        self.assertFalse(returned.move_id)
        self.assertEqual(self.invoice.amount_residual, 0.0)
        # "in_payment" when Accounting (Enterprise) is installed
        self.assertIn(self.invoice.payment_state, ("paid", "in_payment"))
        self.assertFalse(self.invoice.returned_payment)
        self.assertTrue(self.receivable_line.reconciled)
        returned.action_draft()
        self.assertEqual(returned.state, "draft")
        returned.unlink()

    def test_02_partial_return_and_new_collection(self):
        returned = self.payment_return
        returned.line_ids.amount = 200.0
        returned.action_confirm()
        self.assertEqual(self.invoice.payment_state, "partial")
        self.assertEqual(self.invoice.amount_residual, 200.0)
        history = self.invoice.invoice_payments_widget["content"]
        self.assertEqual(len(history), 3)
        self.assertEqual(sum(row["amount"] for row in history), 300.0)
        self.assertEqual(
            [row["amount"] for row in history if row.get("returned")], [-200.0]
        )
        returned.action_cancel()
        self.assertEqual(self.invoice.amount_residual, 0.0)
        self.assertFalse(self.invoice.returned_payment)
        returned.action_draft()
        returned.action_confirm()
        new_payment = self._pay_invoice(self.invoice, date="2026-06-04")
        self.assertEqual(self.invoice.amount_residual, 0.0)
        self.assertTrue(self.receivable_line.reconciled)
        self.assertEqual(self._payment_lines(new_payment).credit, 200.0)
        history = self.invoice.invoice_payments_widget["content"]
        self.assertEqual(len(history), 4)
        self.assertEqual(sum(row["amount"] for row in history), 500.0)
        self.assertEqual(
            [row["amount"] for row in history if row.get("returned")], [-200.0]
        )
        self.assertTrue(self.invoice.returned_payment)

    def test_03_matching_imported_batch(self):
        cases = []
        self.payment_move.write(
            {"ref": "Original collection", "payment_reference": False}
        )
        # A payment reference takes precedence over an invoice with that number.
        for kind in ("reference", "bank_reference", "invoice", "entry", "label"):
            invoice = self._create_invoice()
            payment = self._pay_invoice(invoice)
            move = payment.move_id
            move.write({"ref": "Edited memo", "payment_reference": False})
            payment_line = self._payment_lines(payment)
            if kind == "reference":
                move.ref = self.invoice.name
                reference = move.ref
            elif kind == "bank_reference":
                move.payment_reference = "BANK/EXTERNAL/001"
                reference = move.payment_reference
            elif kind == "invoice":
                reference = invoice.name
            elif kind == "entry":
                reference = move.name
            else:
                payment_line.name = "Reconciled payment label"
                reference = payment_line.name
            cases.append((reference, payment_line, invoice))

        grouped = self._create_invoice() | self._create_invoice()
        payment = self._pay_invoice(grouped)
        payment.move_id.write({"ref": "GROUP/001", "payment_reference": False})
        cases.append((grouped[0].name, self._payment_lines(payment), grouped))

        bank_invoice = self._create_invoice()
        receivable = bank_invoice.line_ids.filtered(
            lambda line: line.account_type == "asset_receivable"
        )
        statement = self.env["account.bank.statement.line"].create(
            {
                "journal_id": self.bank_journal.id,
                "date": "2026-06-02",
                "partner_id": self.partner.id,
                "payment_ref": "Bank transfer",
                "amount": 500.0,
                "counterpart_account_id": receivable.account_id.id,
            }
        )
        bank_line = statement.move_id.line_ids.filtered(
            lambda line: line.account_type == "asset_receivable"
        )
        (bank_line | receivable).reconcile()
        cases.append((bank_invoice.name, bank_line, bank_invoice))

        # A credit note reconciled with an invoice must not be returned as a payment.
        invoice = self._create_invoice()
        credit_note = self.invoice.copy({"move_type": "out_refund"})
        credit_note.invoice_line_ids.price_unit = 20.0
        credit_note.action_post()
        (invoice | credit_note).line_ids.filtered(
            lambda line: line.account_type == "asset_receivable"
        ).reconcile()
        payment = self._pay_invoice(invoice)
        payment.move_id.write({"ref": "Net collection", "payment_reference": False})
        cases.append((invoice.name, self._payment_lines(payment), invoice))

        split_invoice = self._create_invoice()
        split_payments = self._pay_invoice(split_invoice, 300.0)
        split_payments |= self._pay_invoice(split_invoice, 200.0)
        split_payments.move_id.write(
            {"ref": "SHARED/SPLIT", "payment_reference": False}
        )
        returned = self._create_return(
            [
                {
                    "reference": reference,
                    **(
                        {"amount": 200.0, "concept": "Manual partial return"}
                        if index == 0
                        else {}
                    ),
                }
                for index, (reference, _payment_line, _invoice) in enumerate(cases)
            ]
            + [
                {"reference": "SHARED/SPLIT"},
                {"reference": split_invoice.name},
                {"reference": "UNKNOWN"},
                {"reference": False},
            ],
            state="imported",
        )
        returned.button_match()
        for line, (_reference, payment_line, _invoice) in zip(
            returned.line_ids, cases, strict=False
        ):
            self.assertEqual(line.move_line_ids, payment_line, line.reference)
            self.assertEqual(line.partner_id, self.partner)
            self.assertEqual(line.partner_name, self.partner.name)
            self.assertEqual(
                line.amount,
                200.0 if line == returned.line_ids[0] else payment_line.credit,
            )
        self.assertEqual(returned.line_ids[0].concept, "Manual partial return")
        pending = returned.line_ids[len(cases) :]
        self.assertFalse(pending.move_line_ids)
        self.assertEqual(returned.state, "imported")
        with self.assertRaises(UserError):
            returned.action_confirm()

        # Resolve the shared reference using the individual payment references.
        pending[1:].unlink()
        for index, payment in enumerate(split_payments):
            payment.move_id.ref = f"SPLIT/{index}"
        pending[0].reference = split_payments[0].move_id.ref
        self.env["payment.return.line"].create(
            {
                "return_id": returned.id,
                "reference": split_payments[1].move_id.ref,
            }
        )
        returned.button_match()
        self.assertEqual(
            returned.line_ids[-2:].move_line_ids, self._payment_lines(split_payments)
        )
        self.assertEqual(returned.total_amount, sum(returned.line_ids.mapped("amount")))
        returned.action_confirm()
        self.assertEqual(returned.state, "done")
        self.assertEqual(cases[0][2].amount_residual, 200.0)
        self.assertEqual(grouped.mapped("amount_residual"), [500.0, 500.0])
        self.assertEqual(bank_invoice.amount_residual, 500.0)
        self.assertEqual(invoice.amount_residual, 300.0)
        self.assertEqual(split_invoice.amount_residual, 500.0)
        returned.action_cancel()
        self.assertFalse(
            (grouped | bank_invoice | invoice | split_invoice).filtered(
                "returned_payment"
            )
        )
        self.assertEqual(split_invoice.amount_residual, 0.0)

    def test_04_extension_assignments_and_duplicates(self):
        other_invoice = self._create_invoice()
        other_payment = self._pay_invoice(other_invoice)
        assigned = self.payment_line | self._payment_lines(other_payment)
        third_invoice = self._create_invoice()
        third_payment = self._pay_invoice(third_invoice)
        third_payment.move_id.ref = "THIRD/PAYMENT"
        returned = self._create_return(
            [
                {
                    "move_line_ids": [Command.set(assigned.ids)],
                    "reference": third_payment.move_id.ref,
                },
                {"reference": third_payment.move_id.ref},
            ]
        )
        # ISO importers call the matching flow with their preassigned lines too.
        with patch.object(
            type(returned), "_get_lines_to_match", return_value=returned.line_ids
        ):
            returned.button_match()
        self.assertEqual(returned.line_ids[0].move_line_ids, assigned)
        self.assertEqual(returned.line_ids[0].amount, 1000.0)
        self.assertEqual(returned.line_ids[0].partner_id, self.partner)
        self.assertEqual(
            returned.line_ids[1].move_line_ids, self._payment_lines(third_payment)
        )
        duplicate = self.env["payment.return.line"].create(
            {
                "return_id": returned.id,
                "reference": self.payment_move.name,
            }
        )
        with self.assertRaises(ValidationError):
            returned.button_match()
        self.assertFalse(duplicate.move_line_ids)
        duplicate.unlink()
        returned.action_confirm()
        self.assertEqual(returned.total_amount, 1500.0)
        self.assertEqual(
            (self.invoice | other_invoice | third_invoice).mapped("amount_residual"),
            [500.0, 500.0, 500.0],
        )
        duplicate_return = self._create_return([{"reference": self.payment_move.name}])
        with self.assertRaises(ValidationError):
            duplicate_return.button_match()
        self.assertFalse(duplicate_return.line_ids.move_line_ids)
        returned.action_cancel()
        self.assertFalse(
            (self.invoice | other_invoice | third_invoice).filtered("returned_payment")
        )

    def test_05_foreign_currency_return_and_cancellation(self):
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
        invoice = self._create_invoice(
            currency_id=currency.id, invoice_date="2025-06-01"
        )
        payment = self._pay_invoice(invoice, date="2026-06-01")
        payment_line = self._payment_lines(payment)
        payment.move_id.write({"ref": False, "payment_reference": False})
        returned = self._create_return(
            [
                {
                    "reference": invoice.name,
                    "amount": payment_line.credit * 0.4,
                }
            ]
        )
        returned.button_match()
        self.assertEqual(returned.line_ids.move_line_ids, payment_line)
        returned.action_confirm()
        self.assertAlmostEqual(invoice.amount_residual, 200.0)
        self.assertAlmostEqual(sum(returned.move_id.line_ids.mapped("balance")), 0.0)
        widget = invoice.invoice_payments_widget
        returned_row = next(row for row in widget["content"] if row.get("returned"))
        current_rows = [row for row in widget["content"] if not row.get("returned")]
        self.assertEqual(len(current_rows), 2)
        self.assertAlmostEqual(sum(row["amount"] for row in current_rows), 500.0)
        self.assertAlmostEqual(returned_row["amount"], -200.0)
        self.assertEqual(returned_row["currency_id"], currency.id)
        self.assertTrue(any(row["amount_foreign_currency"] for row in current_rows))
        self.assertTrue(widget["exchange_info"]["line_ids"])
        exchange_moves = (
            self.env["account.move.line"]
            .browse(widget["exchange_info"]["line_ids"])
            .move_id
        )
        self.assertFalse(
            {row["move_id"] for row in widget["content"]} & set(exchange_moves.ids)
        )
        returned.action_cancel()
        self.assertAlmostEqual(invoice.amount_residual, 0.0)
        self.assertFalse(invoice.returned_payment)

    def test_06_company_and_partner_isolation(self):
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
        returned_b = self.env["payment.return"].create(
            {
                "company_id": company_b.id,
                "journal_id": journal_b.id,
                "line_ids": [Command.create({"reference": "SHARED/CUSTOMERS"})],
            }
        )
        another_partner = self.env["res.partner"].create({"name": "Other customer"})
        other_invoice = self._create_invoice(partner_id=another_partner.id)
        other_payment = self._pay_invoice(other_invoice)
        (self.payment_move | other_payment.move_id).write(
            {
                "ref": "SHARED/CUSTOMERS",
                "payment_reference": False,
            }
        )
        returned = self._create_return(
            [
                {"reference": "SHARED/CUSTOMERS", "partner_id": self.partner.id},
                {"reference": "SHARED/CUSTOMERS"},
                {"reference": self.invoice.name, "partner_id": another_partner.id},
                {"reference": self.payment_move.name, "partner_id": another_partner.id},
                {"reference": self.payment_line.name, "partner_id": another_partner.id},
            ]
        )
        returned_b.button_match()
        self.assertFalse(returned_b.line_ids.move_line_ids)
        accounts_b = (
            self.env["account.account"]
            .with_company(company_b)
            .create(
                [
                    {
                        "name": "Other company receivable",
                        "code": "BRCV",
                        "account_type": "asset_receivable",
                        "reconcile": True,
                    },
                    {
                        "name": "Other company bank",
                        "code": "BCASH",
                        "account_type": "asset_cash",
                    },
                ]
            )
        )
        payment_b = (
            self.env["account.move"]
            .with_company(company_b)
            .create(
                {
                    "journal_id": journal_b.id,
                    "date": "2026-06-02",
                    "ref": "SHARED/CUSTOMERS",
                    "line_ids": [
                        Command.create(
                            {
                                "account_id": accounts_b[0].id,
                                "name": "Other company collection",
                                "partner_id": self.partner.id,
                                "credit": 500.0,
                            }
                        ),
                        Command.create(
                            {"account_id": accounts_b[1].id, "debit": 500.0}
                        ),
                    ],
                }
            )
        )
        payment_b.action_post()
        returned_b.button_match()
        self.assertEqual(
            returned_b.line_ids.move_line_ids,
            payment_b.line_ids.filtered(lambda line: line.credit),
        )
        returned.button_match()
        self.assertEqual(returned.line_ids[0].move_line_ids, self.payment_line)
        self.assertFalse(returned.line_ids[1:].move_line_ids)
        returned.line_ids[1:].unlink()
        user = self.env["res.users"].create(
            {
                "name": "Company A accountant",
                "login": "company-a-accountant",
                "company_id": company_a.id,
                "company_ids": [Command.set(company_a.ids)],
                "group_ids": [
                    Command.set([self.env.ref("account.group_account_user").id])
                ],
            }
        )
        visible = (
            self.env["payment.return"]
            .with_user(user)
            .with_context(allowed_company_ids=company_a.ids)
        )
        self.assertNotIn(returned_b, visible.search([]))
        self.assertNotIn(
            returned_b.line_ids,
            self.env["payment.return.line"]
            .with_user(user)
            .with_context(allowed_company_ids=company_a.ids)
            .search([]),
        )
        returned.with_user(user).action_confirm()
        self.assertEqual(self.invoice.amount_residual, 500.0)
        self.assertEqual(other_invoice.amount_residual, 0.0)
        returned.with_user(user).action_cancel()
        self.assertEqual(self.invoice.amount_residual, 0.0)

    def test_07_per_line_invoice_notification_extension(self):
        other_invoice = self._create_invoice()
        other_payment = self._pay_invoice(other_invoice)
        returned = self.payment_return
        returned.line_ids.reference = "First return line"
        self.env["payment.return.line"].create(
            {
                "return_id": returned.id,
                "partner_id": self.partner.id,
                "move_line_ids": [Command.set(self._payment_lines(other_payment).ids)],
                "amount": 500.0,
                "reference": "Second return line",
            }
        )
        original_prepare = type(returned.line_ids)._prepare_invoice_returned_vals

        def prepare_vals(line):
            return dict(original_prepare(line), ref=line.reference)

        with patch.object(
            type(returned.line_ids), "_prepare_invoice_returned_vals", prepare_vals
        ):
            returned.action_confirm()
        self.assertTrue(self.invoice.returned_payment)
        self.assertTrue(other_invoice.returned_payment)
        self.assertEqual(self.invoice.ref, "First return line")
        self.assertEqual(other_invoice.ref, "Second return line")
        returned.action_cancel()
        self.assertFalse((self.invoice | other_invoice).filtered("returned_payment"))
        self.assertTrue(self.receivable_line.reconciled)
        self.assertTrue(self._payment_lines(other_payment).reconciled)
        # An extension may deliberately opt out of updating the invoice values.
        returned.action_draft()
        with patch.object(
            type(returned.line_ids), "_prepare_invoice_returned_vals", return_value={}
        ):
            returned.action_confirm()
        self.assertEqual(returned.state, "done")
        self.assertFalse((self.invoice | other_invoice).filtered("returned_payment"))
        returned.action_cancel()
        self.assertEqual(
            (self.invoice | other_invoice).mapped("amount_residual"), [0, 0]
        )
