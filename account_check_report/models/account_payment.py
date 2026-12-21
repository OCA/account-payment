# 2016-2024 ForgeFlow S.L.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from odoo import api, models


class AccountPayment(models.Model):
    _inherit = "account.payment"

    @api.depends(
        "move_id.line_ids.matched_debit_ids",
        "move_id.line_ids.matched_credit_ids",
        "invoice_ids",
    )
    def _compute_stat_buttons_from_reconciliation(self):
        """Include the direct refunds, which are not linked to the payment."""
        res = super()._compute_stat_buttons_from_reconciliation()
        for rec in self.filtered("id"):
            refunds = rec._get_direct_refunds()
            if not refunds:
                continue
            rec.reconciled_invoice_ids |= refunds.filtered(
                lambda move: move.is_sale_document(include_receipts=True)
            )
            rec.reconciled_bill_ids |= refunds.filtered(
                lambda move: move.is_purchase_document(include_receipts=True)
            )
            rec.reconciled_invoices_count = len(rec.reconciled_invoice_ids)
            rec.reconciled_bills_count = len(rec.reconciled_bill_ids)
        return res

    def _get_direct_refunds(self):
        self.ensure_one()
        if self.payment_type == "outbound":
            move_lines = self.reconciled_bill_ids.line_ids
        else:
            move_lines = self.reconciled_invoice_ids.line_ids
        rec_lines = move_lines.filtered(
            lambda x: x.account_id.reconcile
            and x.account_id == self.destination_account_id
            and x.partner_id == self.partner_id
        )
        invoices = self.env["account.move"]
        # include direct refunds
        if self.partner_type == "customer":
            invoices = rec_lines.mapped(
                "matched_credit_ids.credit_move_id.full_reconcile_id."
                "reconciled_line_ids.move_id"
            ).filtered(lambda i: i.date <= self.date)
        elif self.partner_type == "supplier":
            invoices = rec_lines.mapped(
                "matched_debit_ids.debit_move_id.full_reconcile_id."
                "reconciled_line_ids.move_id"
            ).filtered(lambda i: i.date <= self.date)
        # include other invoices where the payment was applied
        invoices |= rec_lines.mapped(
            "matched_credit_ids.credit_move_id.move_id"
        ) | rec_lines.mapped("matched_debit_ids.debit_move_id.move_id")
        return invoices.filtered(
            lambda move: move != self.move_id and move.is_invoice(include_receipts=True)
        )
