# Copyright 2011-2012 7 i TRIA <http://www.7itria.cat>
# Copyright 2011-2012 Avanzosc <http://www.avanzosc.com>
# Copyright 2013 Tecnativa - Pedro M. Baeza
# Copyright 2014 Markus Schneider <markus.schneider@initos.com>
# Copyright 2016-2023 Tecnativa - Carlos Dauden
# Copyright 2017 Tecnativa - Luis M. Ontalba
# Copyright 2025 ACSONE SA/NV - Hughes Damry
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command


class PaymentReturn(models.Model):
    _name = "payment.return"
    _inherit = "mail.thread"
    _description = "Payment return"
    _order = "date DESC, id DESC"

    company_id = fields.Many2one(
        comodel_name="res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    date = fields.Date(
        string="Return date",
        help="This date will be used as the account entry date.",
        default=lambda x: fields.Date.context_today(x),
    )
    name = fields.Char(
        string="Reference",
        required=True,
        default=lambda self: self.env["ir.sequence"].next_by_code("payment.return"),
    )
    line_ids = fields.One2many(
        comodel_name="payment.return.line",
        inverse_name="return_id",
    )
    journal_id = fields.Many2one(
        comodel_name="account.journal",
        string="Bank journal",
        required=True,
    )
    move_id = fields.Many2one(
        comodel_name="account.move",
        string="Reference to the created journal entry",
        copy=False,
    )
    total_amount = fields.Float(
        compute="_compute_total_amount",
        readonly=True,
        store=False,
    )
    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("imported", "Imported"),
            ("done", "Done"),
            ("cancelled", "Cancelled"),
        ],
        readonly=True,
        default="draft",
        tracking=True,
    )
    payment_method_line_id = fields.Many2one(
        comodel_name="account.payment.method.line",
        domain="[('payment_type', '=', 'inbound'), ('journal_id', '=', journal_id)]",
    )

    @api.constrains("line_ids")
    def _check_duplicate_move_line(self):
        used_move_line_ids = set()
        for line in self.line_ids:
            line._check_matching_move_lines(line.move_line_ids, used_move_line_ids)
            used_move_line_ids.update(line.move_line_ids.ids)

    @api.depends("line_ids.amount")
    def _compute_total_amount(self):
        return_line_model = self.env["payment.return.line"]
        self.total_amount = 0.0
        if not self.ids:
            return
        domain = [("return_id", "in", self.ids)]
        res = return_line_model._read_group(
            domain=domain,
            aggregates=["amount:sum"],
            groupby=["return_id"],
        )
        lines_dict = {}
        for return_rec, amount_sum in res:
            lines_dict[return_rec.id] = amount_sum or 0.0
        for rec in self:
            rec.total_amount = lines_dict.get(rec.id, 0.0)

    def _get_move_amount(self, return_line):
        return return_line.amount

    def _prepare_invoice_returned_vals(self):
        return {"returned_payment": True}

    def _check_can_unlink(self):
        if self.filtered(lambda r: r.state == "done"):
            raise UserError(
                self.env._("You can not remove a payment return if state is 'Done'")
            )

    def unlink(self):
        self._check_can_unlink()
        return super().unlink()

    def _get_lines_to_match(self):
        """Return the lines eligible for automatic matching."""
        return self.mapped("line_ids").filtered(
            lambda x: (not x.move_line_ids) and x.reference
        )

    def button_match(self):
        self._get_lines_to_match()._find_match()

    def _prepare_return_move_vals(self):
        """Prepare the values for the journal entry created from the return.
        :return: Dictionary with the record values.
        """
        self.ensure_one()
        return {
            "name": "/",
            "ref": self.env._("Return %s", self.name or ""),
            "journal_id": self.journal_id.id,
            "date": self.date,
            "company_id": self.company_id.id,
        }

    def _prepare_move_line(self, move, total_amount):
        self.ensure_one()
        account = self.payment_method_line_id.payment_account_id
        if not account:
            payment = self.env["account.payment"].with_company(self.company_id).new()
            account = payment._get_outstanding_account("inbound")
        return {
            "name": move.ref,
            "debit": 0.0,
            "credit": total_amount,
            "account_id": account.id,
            "move_id": move.id,
            "journal_id": move.journal_id.id,
        }

    def action_confirm(self):
        self.ensure_one()
        # Check for incomplete lines
        if self.line_ids.filtered(lambda x: not x.move_line_ids):
            raise UserError(
                self.env._("You must input all moves references in the payment return.")
            )
        AccountMoveLine = self.env["account.move.line"]
        move = self.env["account.move"].create(self._prepare_return_move_vals())
        total_amount = 0.0
        all_move_lines = self.env["account.move.line"]
        to_reconcile_aml_list = []
        for return_line in self.line_ids:
            return_aml_vals = return_line._prepare_return_move_line_vals(move)
            return_aml = AccountMoveLine.with_context(check_move_validity=False).create(
                return_aml_vals
            )
            total_amount += return_aml.debit
            for payment_aml in return_line.move_line_ids:
                # payment_aml: credit on customer account (from payment move)
                # invoice_amls: debit on customer account (from invoice move)
                invoice_amls = payment_aml.matched_debit_ids.mapped("debit_move_id")
                invoice_amls._payment_returned(return_line)
                all_move_lines |= payment_aml
                payment_aml.remove_move_reconcile()
                to_reconcile_aml_list.append(
                    {
                        "payment_aml": payment_aml,
                        "return_aml": return_aml,
                        "invoice_amls": invoice_amls,
                    }
                )
            if return_line.expense_amount:
                expense_lines_vals = return_line._prepare_expense_lines_vals(move)
                AccountMoveLine.with_context(check_move_validity=False).create(
                    expense_lines_vals
                )
            extra_lines_vals = return_line._prepare_extra_move_lines(move)
            AccountMoveLine.create(extra_lines_vals)
        move_line_vals = self._prepare_move_line(move, total_amount)
        # credit_move_line: credit on transfer or bank account
        AccountMoveLine.create(move_line_vals)
        move._post()
        for to_reconcile_aml_dic in to_reconcile_aml_list:
            (
                to_reconcile_aml_dic["payment_aml"] + to_reconcile_aml_dic["return_aml"]
            ).reconcile()
            to_reconcile_aml_dic["payment_aml"].mapped("matched_debit_ids").write(
                {
                    "origin_returned_move_ids": [
                        (6, 0, to_reconcile_aml_dic["invoice_amls"].ids)
                    ]
                }
            )
            # Keep the remaining amount of a partial return reconciled with
            # the invoice while retaining the returned part's traceability.
            payment_aml = to_reconcile_aml_dic["payment_aml"]
            if not payment_aml.company_currency_id.is_zero(payment_aml.amount_residual):
                (payment_aml | to_reconcile_aml_dic["invoice_amls"]).reconcile()
        self.write({"state": "done", "move_id": move.id})
        return True

    def action_cancel(self):
        invoices = self.env["account.move"]
        for move_line in self.mapped("move_id.line_ids").filtered(
            lambda x: x.account_type == "asset_receivable"
        ):
            for partial_line in move_line.matched_credit_ids:
                invoices |= partial_line.origin_returned_move_ids.mapped("move_id")
                lines2reconcile = (
                    partial_line.origin_returned_move_ids | partial_line.credit_move_id
                )
                partial_line.credit_move_id.remove_move_reconcile()
                lines2reconcile.reconcile()
        self.move_id.filtered(lambda move: move.state == "posted").button_draft()
        self.move_id.with_context(force_delete=True).unlink()
        self.write({"state": "cancelled", "move_id": False})
        invoices.check_payment_return()

    def action_draft(self):
        self.write({"state": "draft"})
        return True


class PaymentReturnLine(models.Model):
    _name = "payment.return.line"
    _description = "Payment return lines"

    return_id = fields.Many2one(
        comodel_name="payment.return",
        string="Payment return",
        required=True,
        ondelete="cascade",
    )
    concept = fields.Char(help="Read from imported file. Only for reference.")
    reason_id = fields.Many2one(
        comodel_name="payment.return.reason", string="Return reason"
    )
    reason_additional_information = fields.Char(
        string="Return reason (info)", help="Additional information on return reason."
    )
    reference = fields.Char(help="Reference to match moves from related documents")
    move_line_ids = fields.Many2many(
        comodel_name="account.move.line", string="Payment Reference"
    )
    date = fields.Date(string="Return date", help="Only for reference")
    partner_name = fields.Char(
        readonly=True,
        help="Read from imported file. Only for reference.",
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Customer",
        domain="[('customer_rank', '>', 0)]",
    )
    amount = fields.Float(
        help="Returned amount. Can be different from the move amount",
        digits="Account",
    )
    expense_account = fields.Many2one(
        comodel_name="account.account", string="Charges Account"
    )
    expense_amount = fields.Float(string="Charges Amount")
    expense_partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Charges Partner",
        domain=[("supplier_rank", ">", 0)],
    )

    def _compute_amount(self):
        for line in self:
            line.amount = sum(line.move_line_ids.mapped("credit"))

    @api.onchange("move_line_ids")
    def _onchange_move_line(self):
        self._compute_amount()

    @api.onchange("expense_amount")
    def _onchange_expense_amount(self):
        if self.expense_amount:
            journal = self.return_id.journal_id
            self.expense_account = journal.default_expense_account_id
            self.expense_partner_id = journal.default_expense_partner_id

    def _get_matching_move_lines_base_domain(
        self, amount_field="credit", account_type="asset_receivable"
    ):
        """Build the payment filters shared by every matching strategy."""
        self.ensure_one()
        domain = (
            fields.Domain("company_id", "=", self.return_id.company_id.id)
            & fields.Domain("account_id.account_type", "=", account_type)
            & fields.Domain(amount_field, ">", 0.0)
            & fields.Domain("move_id.exchange_diff_partial_ids", "=", False)
        )
        if self.partner_id:
            domain &= fields.Domain("partner_id", "=", self.partner_id.id)
        return domain

    def _get_matching_move_lines_domain(
        self, amount_field="credit", account_type="asset_receivable"
    ):
        """Build the reference lookup domain."""
        return self._get_matching_move_lines_base_domain(
            amount_field=amount_field, account_type=account_type
        ) & (
            fields.Domain("move_id.ref", "=", self.reference)
            | fields.Domain("move_id.payment_reference", "=", self.reference)
        )

    def _get_matching_invoices_domain(self):
        """Find the posted customer invoice named by the reference."""
        self.ensure_one()
        domain = (
            fields.Domain("company_id", "=", self.return_id.company_id.id)
            & fields.Domain("name", "=", self.reference)
            & fields.Domain("state", "=", "posted")
            & fields.Domain("move_type", "=", "out_invoice")
        )
        if self.partner_id:
            domain &= fields.Domain("partner_id", "=", self.partner_id.id)
        return domain

    def _get_matching_invoice_payment_lines_domain(self):
        """Find payment entries reconciled with the referenced invoice."""
        self.ensure_one()
        base_domain = self._get_matching_move_lines_base_domain()
        entry_domain = fields.Domain("move_id.move_type", "=", "entry") & fields.Domain(
            "move_id.state", "=", "posted"
        )
        invoices = self.env["account.move"].search(self._get_matching_invoices_domain())
        payment_lines = self.env["account.move.line"]
        for invoice in invoices:
            for partial_info in invoice._get_all_reconciled_invoice_partials():
                if not partial_info["is_exchange"]:
                    payment_lines |= partial_info["aml"]
        return base_domain & entry_domain & fields.Domain("id", "in", payment_lines.ids)

    def _get_matching_entry_lines_domain(self):
        """Find payment lines by the journal entry name."""
        self.ensure_one()
        return (
            self._get_matching_move_lines_base_domain()
            & fields.Domain("move_id.move_type", "=", "entry")
            & fields.Domain("move_id.state", "=", "posted")
            & fields.Domain("move_id.name", "=", self.reference)
        )

    def _get_matching_line_name_domain(self):
        """Keep the reconciled journal item label lookup available in 19.0."""
        self.ensure_one()
        return (
            self._get_matching_move_lines_base_domain()
            & fields.Domain("move_id.move_type", "=", "entry")
            & fields.Domain("reconciled", "=", True)
            & fields.Domain("name", "=", self.reference)
        )

    def _get_matching_strategies(self):
        """Return domain builders in priority order, without evaluating them."""
        self.ensure_one()
        return (
            self._get_matching_move_lines_domain,
            self._get_matching_invoice_payment_lines_domain,
            self._get_matching_line_name_domain,
            self._get_matching_entry_lines_domain,
        )

    def _get_matching_move_lines(self):
        """Use the first matching strategy with candidates, even if ambiguous."""
        self.ensure_one()
        move_lines = self.env["account.move.line"]
        if not self.reference:
            return move_lines
        for get_domain in self._get_matching_strategies():
            candidates = move_lines.search(get_domain())
            if candidates:
                return candidates
        return move_lines

    def _check_matching_move_lines(self, move_lines, used_move_line_ids):
        """Validate one allocation against preceding lines and confirmed returns."""
        self.ensure_one()
        if not move_lines:
            return
        if used_move_line_ids.intersection(move_lines.ids) or self.search_count(
            [
                ("move_line_ids", "in", move_lines.ids),
                ("return_id.state", "=", "done"),
            ],
            limit=1,
        ):
            raise ValidationError(
                self.env._(
                    "Payment reference must be unique\n"
                    "Payment Line: %(move_names)s (%(partner_name)s) "
                    "in Payment Return: %(return_name)s",
                    move_names=", ".join(move_lines.mapped("name")),
                    partner_name=self.partner_id.name
                    or ", ".join(move_lines.partner_id.mapped("name")),
                    return_name=self.return_id.name,
                )
            )

    def _prepare_match_vals(self, move_lines):
        """Prepare the values to apply to one matched return line."""
        self.ensure_one()
        if not self.partner_id and len(move_lines.partner_id) > 1:
            raise UserError(
                self.env._("All payments must be owned by the same partner")
            )
        values = {"move_line_ids": [Command.set(move_lines.ids)]}
        if not self.concept:
            values["concept"] = self.env._(
                "Move lines: %(move_names)s",
                move_names=", ".join(move_lines.mapped("name")),
            )
        if not self.partner_id:
            partner = move_lines.partner_id[:1]
            values.update(partner_id=partner.id, partner_name=partner.name)
        if not self.amount:
            values["amount"] = sum(move_lines.mapped("credit"))
        return values

    def _apply_match_vals(self, values_by_line):
        """Apply the prepared values after all matches have been validated."""
        for line, values in values_by_line.items():
            line.write(values)

    def _find_match(self):
        """Resolve the supplied lines and apply their pending values centrally."""
        values_by_line = {}
        lines = self.filtered(lambda line: not line.move_line_ids)
        for line in self - lines:
            values_by_line[line] = line._prepare_match_vals(line.move_line_ids)
        used_move_line_ids = set((self.return_id.line_ids - lines).move_line_ids.ids)
        for line in lines:
            move_lines = line._get_matching_move_lines()
            if len(move_lines) != 1:
                continue
            line._check_matching_move_lines(move_lines, used_move_line_ids)
            used_move_line_ids.update(move_lines.ids)
            values_by_line[line] = line._prepare_match_vals(move_lines)

        self._apply_match_vals(values_by_line)

    def _prepare_invoice_returned_vals(self):
        """Allow extensions to notify each invoice using its own return line."""
        self.ensure_one()
        return self.return_id._prepare_invoice_returned_vals()

    def _prepare_return_move_line_vals(self, move):
        self.ensure_one()
        return {
            "name": self.env._(
                "Return %(return_name)s",
                return_name=self.return_id.name or "",
            ),
            "debit": self.return_id._get_move_amount(self),
            "credit": 0.0,
            "account_id": self.move_line_ids[0].account_id.id,
            "partner_id": self.partner_id.id,
            "journal_id": self.return_id.journal_id.id,
            "move_id": move.id,
        }

    def _prepare_expense_lines_vals(self, move):
        self.ensure_one()
        return [
            {
                "name": move.ref,
                "move_id": move.id,
                "debit": 0.0,
                "credit": self.expense_amount,
                "partner_id": self.expense_partner_id.id,
                "account_id": self.return_id.journal_id.default_account_id.id,
            },
            {
                "move_id": move.id,
                "debit": self.expense_amount,
                "name": move.ref,
                "credit": 0.0,
                "partner_id": self.expense_partner_id.id,
                "account_id": self.expense_account.id,
            },
        ]

    def _prepare_extra_move_lines(self, move):
        """Include possible extra lines in the return journal entry for other
        return concepts.

        :param self: Reference to the payment return line.
        :param move: Reference to the journal entry created for the return.
        :return: A list with dictionaries of the extra move lines to add
        """
        self.ensure_one()
        return []
