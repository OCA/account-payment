# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _can_take_installment_surcharge(self, amount=None):
        """Whether a payment of `amount` can carry interest charged by the
        company: a posted customer invoice, paid for what it still owes."""
        self.ensure_one()
        if (
            self.move_type != "out_invoice"
            or self.state != "posted"
            or self.currency_id.is_zero(self.amount_residual)
        ):
            return False
        return amount is None or not self.currency_id.compare_amounts(
            amount, self.amount_residual
        )
