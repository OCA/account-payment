# Copyright 2026 OERP Canada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, models


class AccountPayment(models.Model):
    _inherit = "account.payment"

    @api.depends("payment_method_line_id", "partner_id")
    def _compute_suitable_payment_token_ids(self):
        res = super()._compute_suitable_payment_token_ids()
        for payment in self.filtered("use_electronic_payment_method"):
            payment.suitable_payment_token_ids |= self.env[
                "payment.token"
            ]._get_commercial_partner_shared_tokens(
                payment.partner_id,
                payment.company_id,
                payment.payment_method_line_id.payment_provider_id,
            )
        return res
