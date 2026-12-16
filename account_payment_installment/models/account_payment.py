# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class AccountPayment(models.Model):
    _name = "account.payment"
    _inherit = ["account.payment", "payment.card.mixin"]

    installments = fields.Integer(string="Card Installments", default=1, copy=False)
    installment_interest_amount = fields.Monetary(
        string="Installment Interest", copy=False
    )
    installment_interest_bearer = fields.Selection(
        selection=[("customer", "Customer"), ("company", "Company")],
        string="Interest Paid By",
        copy=False,
    )
    amount_charged = fields.Monetary(
        compute="_compute_amount_charged",
        store=True,
        readonly=False,
        copy=False,
        help="What the customer pays: the amount, plus the interest when the "
        "card issuer charges it.",
    )
    installment_interest_charged_by = fields.Selection(
        selection=[("provider", "Provider"), ("merchant", "Company")],
        string="Interest Charged By",
        copy=False,
    )
    installment_amount = fields.Monetary(
        compute="_compute_installment_amount", store=True, copy=False
    )

    _sql_constraints = [
        (
            "installments_positive",
            "CHECK(installments >= 1)",
            "A payment has at least one installment.",
        ),
    ]

    @api.depends(
        "amount",
        "installment_interest_amount",
        "installment_interest_bearer",
        "installment_interest_charged_by",
    )
    def _compute_amount_charged(self):
        for payment in self:
            interest = (
                payment.installment_interest_amount
                if payment.installment_interest_bearer == "customer"
                and payment.installment_interest_charged_by != "merchant"
                else 0.0
            )
            payment.amount_charged = payment.currency_id.round(
                payment.amount + interest
            )

    @api.depends("amount_charged", "installments")
    def _compute_installment_amount(self):
        for payment in self:
            payment.installment_amount = payment.currency_id.round(
                payment.amount_charged / max(payment.installments, 1)
            )
