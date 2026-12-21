# Copyright 2023 ForgeFlow S.L. (http://www.forgeflow.com)

from odoo import fields, models

CHECK_LAYOUT = "account_check_printing_report_sslm102.action_report_check_sslm102"


class ResCompany(models.Model):
    _inherit = "res.company"

    account_check_printing_layout = fields.Selection(
        selection_add=[(CHECK_LAYOUT, "sslm102")],
        ondelete={CHECK_LAYOUT: "set default"},
    )
