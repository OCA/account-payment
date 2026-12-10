# Copyright 2026 OERP Canada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.tools import str2bool

DEFAULT_SHARE_PARAM = (
    "account_payment_token_commercial_partner.default_share_payment_tokens"
)


class ResPartner(models.Model):
    _inherit = "res.partner"

    share_payment_tokens = fields.Boolean(
        string="Share Saved Payment Methods",
        default=lambda self: self._default_share_payment_tokens(),
        help="Payment methods saved by this partner or by any of its contacts can "
        "be used to register payments for the partner and all its contacts.",
    )

    @api.model
    def _default_share_payment_tokens(self):
        value = self.env["ir.config_parameter"].sudo().get_param(DEFAULT_SHARE_PARAM)
        return str2bool(value or "False", default=False)

    def _compute_payment_token_count(self):
        res = super()._compute_payment_token_count()
        sharing_partners = self.filtered("share_payment_tokens").filtered(
            lambda partner: partner == partner.commercial_partner_id
        )
        if not sharing_partners:
            return res
        token_counts = self.env["payment.token"]._read_group(
            [("partner_id.commercial_partner_id", "in", sharing_partners.ids)],
            ["partner_id"],
            ["__count"],
        )
        count_by_commercial_partner = dict.fromkeys(sharing_partners, 0)
        for token_partner, count in token_counts:
            count_by_commercial_partner[token_partner.commercial_partner_id] += count
        for partner in sharing_partners:
            partner.payment_token_count = count_by_commercial_partner[partner]
        return res

    @api.model
    def _commercial_fields(self):
        return super()._commercial_fields() + ["share_payment_tokens"]

    def action_view_payment_tokens(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "payment.action_payment_token"
        )
        action["context"] = {"create": False, "edit": False}
        if self.share_payment_tokens and self == self.commercial_partner_id:
            action["domain"] = [("partner_id.commercial_partner_id", "=", self.id)]
        else:
            action["context"]["search_default_partner_id"] = self.id
        return action
