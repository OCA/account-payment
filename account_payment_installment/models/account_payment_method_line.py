# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class AccountPaymentMethodLine(models.Model):
    _inherit = "account.payment.method.line"

    def _can_post_interest(self):
        """Whether a payment of this line can post the interest of the company.

        The interest is a line of the journal entry of the payment, which is
        only created when the payment has an outstanding account. The
        Community edition fills it by itself when the payment is created; with
        the accounting app it has to be set on the payment method line.
        """
        if len(self) != 1:
            return False
        return bool(
            self.payment_account_id
            or self.env["account.move"]._get_invoice_in_payment_state() != "in_payment"
        )
