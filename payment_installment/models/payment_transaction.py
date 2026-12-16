# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class PaymentTransaction(models.Model):
    _name = "payment.transaction"
    _inherit = ["payment.transaction", "payment.card.mixin"]

    _sql_constraints = [
        (
            "installments_positive",
            "CHECK(installments >= 1)",
            "A transaction has at least one installment.",
        ),
    ]

    installments = fields.Integer(
        string="Card Installments", default=1, readonly=True, copy=False
    )
    installment_interest_amount = fields.Monetary(
        string="Installment Interest", readonly=True, copy=False
    )
    installment_interest_bearer = fields.Selection(
        selection=[("customer", "Customer"), ("company", "Company")],
        string="Interest Paid By",
        readonly=True,
        copy=False,
    )
    installment_interest_charged_by = fields.Selection(
        selection=[("provider", "Provider"), ("merchant", "Company")],
        string="Interest Charged By",
        readonly=True,
        copy=False,
        help="Provider: the provider (or the card issuer) charges the interest "
        "on top of the amount. Company: the company charges it and the amount "
        "of the transaction already includes it.",
    )
    amount_charged = fields.Monetary(
        compute="_compute_amount_charged",
        store=True,
        readonly=True,
        copy=False,
        help="The amount plus the interest paid by the customer.",
    )
    installment_amount = fields.Monetary(
        compute="_compute_installment_amount",
        store=True,
        readonly=True,
        copy=False,
    )

    @api.depends(
        "amount",
        "installment_interest_amount",
        "installment_interest_bearer",
        "installment_interest_charged_by",
    )
    def _compute_amount_charged(self):
        for tx in self:
            interest = (
                tx.installment_interest_amount
                if tx.installment_interest_bearer == "customer"
                and tx.installment_interest_charged_by != "merchant"
                else 0.0
            )
            tx.amount_charged = tx.currency_id.round(tx.amount + interest)

    @api.depends("amount_charged", "installments")
    def _compute_installment_amount(self):
        for tx in self:
            tx.installment_amount = tx.currency_id.round(
                tx.amount_charged / max(tx.installments, 1)
            )
