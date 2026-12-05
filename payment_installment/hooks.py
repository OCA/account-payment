# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tools.sql import column_exists, create_column


def pre_init_hook(env):
    """Create and fill the stored columns of the transactions with SQL: on a
    database with many transactions, computing them one by one at the
    installation is slow."""
    cr = env.cr
    if not column_exists(cr, "payment_transaction", "installments"):
        create_column(cr, "payment_transaction", "installments", "int4")
        cr.execute("UPDATE payment_transaction SET installments = 1")
    for column in ("amount_charged", "installment_amount"):
        if not column_exists(cr, "payment_transaction", column):
            create_column(cr, "payment_transaction", column, "numeric")
    cr.execute(
        "UPDATE payment_transaction SET amount_charged = amount "
        "WHERE amount_charged IS NULL"
    )
    cr.execute(
        "UPDATE payment_transaction SET installment_amount = amount "
        "WHERE installment_amount IS NULL"
    )
