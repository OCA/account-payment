# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tests import tagged

from ..hooks import pre_init_hook
from .test_installment_plan import InstallmentCommon


@tagged("post_install", "-at_install")
class TestPaymentTransaction(InstallmentCommon):
    def test_single_installment_by_default(self):
        tx = self._create_transaction("redirect", amount=1000.0)
        self.assertEqual(tx.installments, 1)
        self.assertEqual(tx.installment_amount, 1000.0)
        self.assertEqual(tx.amount_charged, 1000.0)

    def test_interest_paid_by_the_customer(self):
        tx = self._create_transaction(
            "redirect",
            amount=1000.0,
            installments=10,
            installment_interest_amount=50.0,
            installment_interest_bearer="customer",
        )
        self.assertEqual(tx.amount, 1000.0)
        self.assertEqual(tx.amount_charged, 1050.0)
        self.assertEqual(tx.installment_amount, 105.0)
        tx.installments = 5
        self.assertEqual(tx.installment_amount, 210.0)
        tx.amount_charged = 1062.5
        self.assertEqual(tx.amount_charged, 1062.5)
        self.assertEqual(tx.installment_amount, 212.5)

    def test_interest_charged_by_the_company_is_in_the_amount(self):
        tx = self._create_transaction(
            "redirect",
            amount=1100.0,
            installments=10,
            installment_interest_amount=100.0,
            installment_interest_bearer="customer",
            installment_interest_charged_by="merchant",
        )
        self.assertEqual(tx.amount_charged, 1100.0)
        self.assertEqual(tx.installment_amount, 110.0)

    def test_card_data(self):
        brand = self.env["payment.method"].create(
            {
                "name": "Brand",
                "code": "brand_card_test",
                "primary_payment_method_id": self.payment_method.id,
                "active": True,
            }
        )
        tx = self._create_transaction(
            "redirect",
            card_brand_id=brand.id,
            acquirer_reference="123456",
            authorization_code="A1B2C3",
        )
        self.assertEqual(
            tx._get_card_values(),
            {
                "card_brand_id": brand.id,
                "acquirer_reference": "123456",
                "authorization_code": "A1B2C3",
            },
        )

    def test_interest_paid_by_the_company(self):
        tx = self._create_transaction(
            "redirect",
            amount=1000.0,
            installments=10,
            installment_interest_amount=50.0,
            installment_interest_bearer="company",
        )
        self.assertEqual(tx.amount_charged, 1000.0)
        self.assertEqual(tx.installment_amount, 100.0)

    def test_pre_init_hook_fills_the_columns_of_the_transactions(self):
        tx = self._create_transaction("redirect", amount=1000.0)
        self.env.flush_all()
        cr = self.env.cr
        for column in ("amount_charged", "installment_amount", "installments"):
            cr.execute(f"ALTER TABLE payment_transaction DROP COLUMN {column}")  # noqa: S608
        pre_init_hook(self.env)
        self.env.invalidate_all()
        cr.execute(
            "SELECT installments, amount_charged, installment_amount "
            "FROM payment_transaction WHERE id = %s",
            (tx.id,),
        )
        self.assertEqual(cr.fetchone(), (1, 1000.0, 1000.0))
        pre_init_hook(self.env)
