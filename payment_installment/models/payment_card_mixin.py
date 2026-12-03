# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class PaymentCardMixin(models.AbstractModel):
    _name = "payment.card.mixin"
    _description = "Card Data of a Payment"

    card_brand_id = fields.Many2one(
        comodel_name="payment.method",
        string="Card Brand",
        domain="[('is_primary', '=', False)]",
        copy=False,
    )
    acquirer_reference = fields.Char(
        copy=False,
        help="Reference of the payment at the card acquirer, as printed on the "
        "receipt and on the acquirer statements (NSU in Brazil).",
    )
    authorization_code = fields.Char(copy=False)

    def _get_card_values(self):
        self.ensure_one()
        return {
            "card_brand_id": self.card_brand_id.id,
            "acquirer_reference": self.acquirer_reference,
            "authorization_code": self.authorization_code,
        }
