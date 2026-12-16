# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tools.sql import column_exists, create_column


def pre_init_hook(env):
    """Create and fill the stored columns of the payments with SQL: on a
    database with many payments, computing them one by one at the installation
    is slow."""
    cr = env.cr
    if not column_exists(cr, "account_payment", "installments"):
        create_column(cr, "account_payment", "installments", "int4")
        cr.execute("UPDATE account_payment SET installments = 1")
    for column in ("amount_charged", "installment_amount"):
        if not column_exists(cr, "account_payment", column):
            create_column(cr, "account_payment", column, "numeric")
    cr.execute(
        "UPDATE account_payment SET amount_charged = amount "
        "WHERE amount_charged IS NULL"
    )
    cr.execute(
        "UPDATE account_payment SET installment_amount = amount "
        "WHERE installment_amount IS NULL"
    )
