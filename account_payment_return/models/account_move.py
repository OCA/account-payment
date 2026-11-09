# Copyright 2016 Tecnativa Carlos Dauden
# Copyright 2025 ACSONE SA/NV - Hughes Damry
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).


from odoo import api, fields, models
from odoo.tools import formatLang


class AccountMove(models.Model):
    _inherit = "account.move"

    returned_payment = fields.Boolean(
        string="Payment returned",
        help="Invoice has been included on a payment that has been returned later.",
        copy=False,
    )

    def _payment_returned(self, return_line):
        vals = return_line._prepare_invoice_returned_vals()
        if vals:
            self.write(vals)

    def check_payment_return(self):
        returned_invoices = (
            self.env["account.partial.reconcile"]
            .search([("origin_returned_move_ids.move_id", "in", self.ids)])
            .mapped("origin_returned_move_ids.move_id")
        )
        returned_invoices.filtered(lambda x: not x.returned_payment).write(
            {"returned_payment": True}
        )
        (self - returned_invoices).filtered("returned_payment").write(
            {"returned_payment": False}
        )

    def prepare_values_returned_widget(self, line, partial_info, is_return=False):
        move = line.move_id
        payment = line.payment_id
        foreign_currency = (
            line.currency_id
            if line.amount_currency and line.currency_id != line.company_id.currency_id
            else False
        )
        reconciliation_ref = f"{move.name} ({move.ref})" if move.ref else move.name
        return {
            "name": line.name,
            "journal_name": line.journal_id.name,
            "company_name": line.journal_id.company_id.name
            if line.journal_id.company_id != move.company_id
            else False,
            "amount": partial_info["amount"],
            "currency_id": partial_info["currency"].id,
            "date": fields.Date.to_string(line.date),
            "partial_id": partial_info["partial_id"],
            "account_payment_id": payment.id,
            "payment_method_name": payment.payment_method_line_id.name,
            "move_id": move.id,
            "is_refund": move.move_type in ["in_refund", "out_refund"],
            "ref": reconciliation_ref,
            "is_exchange": False,
            "can_open_move": self.env.user.has_group("account.group_account_readonly")
            or bool(move.origin_payment_id)
            or move.is_invoice(include_receipts=True),
            # Cancel the return to restore its original reconciliation and links.
            "can_unreconcile": False,
            "amount_company_currency": formatLang(
                self.env,
                abs(partial_info["company_amount"]),
                currency_obj=line.company_id.currency_id,
            ),
            "amount_foreign_currency": formatLang(
                self.env,
                abs(partial_info["foreign_amount"]),
                currency_obj=foreign_currency,
            )
            if foreign_currency
            else None,
            "returned": is_return,
        }

    @api.depends("returned_payment")
    def _compute_payments_widget_reconciled_info(self):
        res = super()._compute_payments_widget_reconciled_info()
        for move in self.filtered("returned_payment"):
            # Keep core's current payments, exchange information and access rules.
            payments_widget_vals = move.invoice_payments_widget or {
                "outstanding": False,
                "content": [],
                "exchange_info": {
                    "line_ids": [],
                    "exchange_amount": 0.0,
                    "label": "",
                    "exchange_amount_formatted": formatLang(
                        self.env, 0.0, currency_obj=move.company_currency_id
                    ),
                },
            }
            payments_widget_vals.update(
                move_id=move.id, title=self.env._("Returned on")
            )
            values_returned = payments_widget_vals["content"]
            move_reconciles = self.env["account.partial.reconcile"].search(
                [("origin_returned_move_ids.move_id", "=", move.id)]
            )
            for move_reconcile in move_reconciles:
                payment_ret = move_reconcile.debit_move_id
                payment = move_reconcile.credit_move_id
                amount = move_reconcile.amount
                if payment.currency_id == move.currency_id:
                    amount = move_reconcile.credit_amount_currency
                elif payment.balance:
                    invoice_line = (
                        move_reconcile.origin_returned_move_ids.filtered_domain(
                            [("move_id", "=", move.id)]
                        )[:1]
                    )
                    amount *= abs(invoice_line.amount_currency / payment.balance)
                partial_info = {
                    "partial_id": move_reconcile.id,
                    "currency": move.currency_id,
                    "amount": amount,
                    "company_amount": move_reconcile.amount,
                    "foreign_amount": move_reconcile.credit_amount_currency,
                }
                values_returned.append(
                    move.prepare_values_returned_widget(payment, partial_info)
                )
                values_returned.append(
                    move.prepare_values_returned_widget(
                        payment_ret,
                        dict(
                            partial_info,
                            amount=-amount,
                            foreign_amount=move_reconcile.debit_amount_currency,
                        ),
                        True,
                    )
                )
            payments_widget_vals["content"] = sorted(
                values_returned, key=lambda row: (row["date"], row["partial_id"])
            )
            move.invoice_payments_widget = payments_widget_vals
        return res


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    partial_reconcile_returned_ids = fields.Many2many(
        comodel_name="account.partial.reconcile",
        relation="account_partial_reconcile_account_move_line_rel",
        column1="move_line_id",
        column2="partial_reconcile_id",
        copy=False,
    )

    def _payment_returned(self, return_line):
        self.mapped("move_id")._payment_returned(return_line)


class AccountPartialReconcile(models.Model):
    _inherit = "account.partial.reconcile"

    origin_returned_move_ids = fields.Many2many(
        comodel_name="account.move.line",
        relation="account_partial_reconcile_account_move_line_rel",
        column1="partial_reconcile_id",
        column2="move_line_id",
        copy=False,
    )
