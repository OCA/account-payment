# Copyright 2026 OERP Canada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from unittest.mock import patch

from odoo import Command
from odoo.tests import new_test_user, tagged

from odoo.addons.account_payment.tests.common import AccountPaymentCommon


@tagged("post_install", "-at_install")
class TestSharedPaymentTokens(AccountPaymentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner.is_company = True
        cls.contact, cls.other_contact = cls.env["res.partner"].create(
            [{"name": name, "parent_id": cls.partner.id} for name in ("A", "B")]
        )
        cls.contact_token = cls._create_token(cls, partner_id=cls.contact.id)
        cls.other_partner = cls.env["res.partner"].create(
            {"name": "Other Company", "is_company": True}
        )
        cls.other_partner_token = cls._create_token(
            cls, partner_id=cls.other_partner.id
        )

    def _create_invoice(self, partner):
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": partner.id,
                "invoice_line_ids": [
                    Command.create({"name": "test line", "price_unit": 100.0})
                ],
            }
        )
        invoice.action_post()
        return invoice

    def _payment_method_line(self):
        return self.company_data[
            "default_journal_bank"
        ].inbound_payment_method_line_ids.filtered(
            lambda line: line.payment_provider_id == self.dummy_provider
        )

    def _register_wizard(self, invoices):
        context = invoices.action_register_payment()["context"]
        return (
            self.env["account.payment.register"]
            .with_context(**context)
            .create({"payment_method_line_id": self._payment_method_line().id})
        )

    def test_company_invoice_without_sharing(self):
        """Standard behaviour is kept when sharing is disabled."""
        with self.mocked_get_payment_method_information():
            wizard = self._register_wizard(self._create_invoice(self.partner))
            self.assertFalse(wizard.suitable_payment_token_ids)

    def test_company_invoice_with_sharing(self):
        """A contact's token is offered on an invoice addressed to the company."""
        self.partner.share_payment_tokens = True
        with self.mocked_get_payment_method_information():
            wizard = self._register_wizard(self._create_invoice(self.partner))
            self.assertEqual(wizard.suitable_payment_token_ids, self.contact_token)

    def test_sibling_contact_invoice_with_sharing(self):
        """A contact's token is offered on an invoice of another contact."""
        self.partner.share_payment_tokens = True
        with self.mocked_get_payment_method_information():
            wizard = self._register_wizard(self._create_invoice(self.other_contact))
            self.assertEqual(wizard.suitable_payment_token_ids, self.contact_token)

    def test_other_company_tokens_never_offered(self):
        """Tokens of another commercial entity are never offered."""
        self.partner.share_payment_tokens = True
        with self.mocked_get_payment_method_information():
            wizard = self._register_wizard(self._create_invoice(self.partner))
            self.assertNotIn(
                self.other_partner_token, wizard.suitable_payment_token_ids
            )

    def test_subsidiary_company_tokens_never_offered(self):
        """A company under the shared company is its own commercial entity."""
        self.partner.share_payment_tokens = True
        subsidiary = self.env["res.partner"].create(
            {"name": "Subsidiary", "is_company": True, "parent_id": self.partner.id}
        )
        subsidiary_token = self._create_token(partner_id=subsidiary.id)
        with self.mocked_get_payment_method_information():
            wizard = self._register_wizard(self._create_invoice(self.partner))
            self.assertNotIn(subsidiary_token, wizard.suitable_payment_token_ids)

    def test_account_payment_partner_change(self):
        """The payment form follows a partner set after the payment method."""
        self.partner.share_payment_tokens = True
        with self.mocked_get_payment_method_information():
            payment = self.env["account.payment"].create(
                {
                    "payment_type": "inbound",
                    "partner_type": "customer",
                    "amount": 100.0,
                    "journal_id": self.company_data["default_journal_bank"].id,
                    "payment_method_line_id": self._payment_method_line().id,
                }
            )
            self.assertFalse(payment.suitable_payment_token_ids)
            payment.partner_id = self.partner
            self.assertEqual(payment.suitable_payment_token_ids, self.contact_token)

    def test_account_payment_with_sharing(self):
        """The payment form offers the shared tokens as well."""
        self.partner.share_payment_tokens = True
        with self.mocked_get_payment_method_information():
            payment = self.env["account.payment"].create(
                {
                    "payment_type": "inbound",
                    "partner_type": "customer",
                    "partner_id": self.partner.id,
                    "amount": 100.0,
                    "journal_id": self.company_data["default_journal_bank"].id,
                    "payment_method_line_id": self._payment_method_line().id,
                }
            )
            self.assertEqual(payment.suitable_payment_token_ids, self.contact_token)

    def test_default_from_system_parameter(self):
        """New partners take the sharing default from the system parameter."""
        Partner = self.env["res.partner"]
        self.assertFalse(Partner.create({"name": "No Param"}).share_payment_tokens)
        self.env["ir.config_parameter"].sudo().set_param(
            "account_payment_token_commercial_partner.default_share_payment_tokens",
            "True",
        )
        self.assertTrue(Partner.create({"name": "Param On"}).share_payment_tokens)

    def test_contacts_follow_company_sharing(self):
        """Sharing is a commercial field: contacts carry the company value."""
        self.partner.share_payment_tokens = True
        self.assertTrue(self.contact.share_payment_tokens)
        new_contact = self.env["res.partner"].create(
            {"name": "C", "parent_id": self.partner.id}
        )
        self.assertTrue(new_contact.share_payment_tokens)

    def test_company_saved_payment_methods_button(self):
        """The company lists the tokens of its contacts only when sharing."""
        self.assertEqual(self.partner.payment_token_count, 0)
        action = self.partner.action_view_payment_tokens()
        self.assertEqual(
            action["context"]["search_default_partner_id"], self.partner.id
        )
        self.partner.share_payment_tokens = True
        self.partner.invalidate_recordset(["payment_token_count"])
        self.assertEqual(self.partner.payment_token_count, 1)
        self.assertEqual(self.contact.payment_token_count, 1)
        self.assertEqual(self.other_contact.payment_token_count, 0)
        action = self.partner.action_view_payment_tokens()
        self.assertEqual(
            self.env["payment.token"].search(action["domain"]), self.contact_token
        )

    def test_billing_user_sees_shared_tokens(self):
        """A billing user without payment rights gets the shared tokens."""
        self.partner.share_payment_tokens = True
        billing_user = new_test_user(
            self.env, login="billing", groups="account.group_account_invoice"
        )
        invoice = self._create_invoice(self.partner).with_user(billing_user)
        with self.mocked_get_payment_method_information():
            context = invoice.action_register_payment()["context"]
            wizard = (
                self.env["account.payment.register"]
                .with_user(billing_user)
                .with_context(**context)
                .create({"payment_method_line_id": self._payment_method_line().id})
            )
            self.assertEqual(wizard.suitable_payment_token_ids, self.contact_token)

    def test_register_payment_with_shared_token(self):
        """A company invoice is paid with a contact's token (provider mocked)."""
        self.partner.share_payment_tokens = True
        invoice = self._create_invoice(self.partner)
        with self.mocked_get_payment_method_information(), patch(
            "odoo.addons.payment.models.payment_transaction"
            ".PaymentTransaction._send_payment_request",
            autospec=True,
            side_effect=lambda transaction: transaction._set_done(),
        ) as send_request:
            wizard = self._register_wizard(invoice)
            wizard.payment_token_id = self.contact_token
            payments = wizard._create_payments()
        send_request.assert_called_once()
        transaction = payments.payment_transaction_id
        self.assertEqual(transaction.token_id, self.contact_token)
        self.assertEqual(transaction.partner_id, self.partner)
        self.assertEqual(payments.state, "posted")
        self.assertEqual(payments.line_ids.partner_id, self.partner)
