# Copyright 2026 OERP Canada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, models


class PaymentToken(models.Model):
    _inherit = "payment.token"

    @api.model
    def _get_commercial_partner_shared_tokens(self, partner, company, provider):
        """Return the tokens shared within the commercial entity of `partner`.

        Empty unless the commercial partner has `share_payment_tokens` enabled.
        The filters mirror the ones of the standard token selection in
        `account_payment`.
        """
        commercial_partner = partner.commercial_partner_id
        if not provider or not commercial_partner.share_payment_tokens:
            return self.browse()
        return self.sudo().search(
            [
                *self._check_company_domain(company),
                ("partner_id.commercial_partner_id", "=", commercial_partner.id),
                ("provider_id.capture_manually", "=", False),
                ("provider_id", "=", provider.id),
            ]
        )
