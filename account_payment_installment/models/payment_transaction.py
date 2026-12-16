# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    installment_interest_account_id = fields.Many2one(
        comodel_name="account.account", readonly=True, copy=False
    )

    def _create_payment(self, **extra_create_values):
        values = {
            "installments": self.installments,
            "installment_interest_amount": self.installment_interest_amount,
            "installment_interest_bearer": self.installment_interest_bearer,
            "installment_interest_charged_by": self.installment_interest_charged_by,
            "amount_charged": self.amount_charged,
            **self._get_card_values(),
        }
        if self.installment_interest_account_id and self.invoice_ids:
            values["write_off_line_vals"] = self._get_interest_write_off_line_vals()
        return super()._create_payment(**{**values, **extra_create_values})

    def _get_interest_write_off_line_vals(self):
        """The interest charged by the company on a posted invoice: the payment
        settles the invoice and the interest goes to the account of the plan."""
        self.ensure_one()
        company = self.provider_id.company_id
        interest = self.installment_interest_amount
        return [
            {
                "name": self.env._("Installment interest (%sx)", self.installments),
                "account_id": self.installment_interest_account_id.id,
                "partner_id": self.partner_id.commercial_partner_id.id,
                "amount_currency": -interest,
                "balance": -self.currency_id._convert(
                    interest,
                    company.currency_id,
                    company,
                    fields.Date.context_today(self),
                ),
            }
        ]
