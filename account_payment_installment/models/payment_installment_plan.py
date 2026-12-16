# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PaymentInstallmentPlan(models.Model):
    _inherit = "payment.installment.plan"

    journal_ids = fields.Many2many(
        comodel_name="account.journal",
        relation="payment_installment_plan_journal_rel",
        column1="plan_id",
        column2="journal_id",
        string="Journals",
        domain="[('type', 'in', ('bank', 'cash', 'credit'))]",
        help="Journals whose payments can be registered in installments with "
        "this plan, when no payment provider is involved: a card terminal that "
        "is not connected to Odoo, for instance.",
    )
    interest_account_id = fields.Many2one(
        comodel_name="account.account",
        string="Interest Account",
        help="Where the interest charged by the company goes when a posted "
        "invoice is paid: the payment settles the invoice and the interest is "
        "posted to this account. A plan shared by several companies needs an "
        "account that exists in the company of the invoice.",
    )

    @api.constrains("company_id", "journal_ids", "interest_account_id")
    def _check_company_of_journals_and_account(self):
        for plan in self.filtered("company_id"):
            if plan.journal_ids.company_id - plan.company_id:
                raise ValidationError(
                    _("The journals of the plan %s belong to another company.")
                    % plan.display_name
                )
            if plan.interest_account_id and not plan._get_interest_account(
                plan.company_id
            ):
                raise ValidationError(
                    _("The interest account of the plan %s is not of its company.")
                    % plan.display_name
                )

    def _get_interest_account(self, company):
        """Return the interest account if it can be used in `company`, as a
        plan without company can be used by several of them."""
        self.ensure_one()
        account = self.interest_account_id
        if account and (company | company.parent_ids) & account.company_ids:
            return account
        return self.env["account.account"]
