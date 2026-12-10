# Copyright 2026 OERP Canada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, models


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    @api.depends("payment_method_line_id")
    def _compute_suitable_payment_token_ids(self):
        res = super()._compute_suitable_payment_token_ids()
        for wizard in self:
            if not (wizard.can_edit_wizard and wizard.use_electronic_payment_method):
                continue
            wizard.suitable_payment_token_ids |= self.env[
                "payment.token"
            ]._get_commercial_partner_shared_tokens(
                wizard.partner_id,
                wizard.company_id,
                wizard.payment_method_line_id.payment_provider_id,
            )
        return res
