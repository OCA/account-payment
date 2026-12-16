# Copyright 2026 KMEE
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import _
from odoo.exceptions import ValidationError
from odoo.http import request

from odoo.addons.payment.controllers import portal as payment_portal


class PaymentPortal(payment_portal.PaymentPortal):
    @classmethod
    def _validate_transaction_kwargs(cls, kwargs, additional_allowed_keys=()):
        # A class method, so that the call goes on through the controller that
        # Odoo builds from all the installed extensions.
        return super()._validate_transaction_kwargs(
            kwargs,
            additional_allowed_keys=(*additional_allowed_keys, "installments"),
        )

    def _create_transaction(
        self, *args, installments=None, custom_create_values=None, **kwargs
    ):
        """Store the option picked by the payer on the transaction.

        When the interest is charged by the company, the transaction is created
        for the amount plus the interest.
        """
        installments = self._cast_as_int(installments or 1)
        if installments is None:
            raise ValidationError(_("The number of installments is not valid."))
        if installments > 1:
            documents = self._get_installment_documents(custom_create_values, kwargs)
            option = self._get_installment_option(installments, documents, **kwargs)
            values = {
                "installments": installments,
                "installment_interest_amount": option["interest_amount"],
                "installment_interest_bearer": option["interest_bearer"],
            }
            if option.get("interest_charged_by") == "merchant":
                currency = request.env["res.currency"].browse(kwargs.get("currency_id"))
                kwargs["amount"] = currency.round(
                    kwargs["amount"] + option["interest_amount"]
                )
                provider_sudo = (
                    request.env["payment.provider"]
                    .sudo()
                    .browse(kwargs.get("provider_id"))
                )
                method_sudo = (
                    request.env["payment.method"]
                    .sudo()
                    .browse(kwargs.get("payment_method_id"))
                )
                values.update(
                    installment_interest_charged_by="merchant",
                    **provider_sudo._get_installment_surcharge_values(
                        method_sudo, **documents
                    ),
                )
            custom_create_values = {**(custom_create_values or {}), **values}
        return super()._create_transaction(
            *args, custom_create_values=custom_create_values, **kwargs
        )

    @classmethod
    def _get_installment_documents(cls, custom_create_values, kwargs):
        """Return the ids of the single document paid, by kind. The modules that
        know a kind of document (invoice, sales order) add it."""
        return {}

    @staticmethod
    def _get_single_document_id(custom_create_values, field_name):
        commands = (custom_create_values or {}).get(field_name) or []
        ids = [
            record_id
            for command in commands
            if command[0] == 6
            for record_id in command[2]
        ]
        return ids[0] if len(ids) == 1 else None

    def _get_installment_option(self, installments, documents, **kwargs):
        """Return the option chosen by the payer, if the provider offers it."""
        if kwargs.get("is_validation") or kwargs.get("flow") == "token":
            raise ValidationError(
                _("A saved payment method is charged in a single installment.")
            )
        provider_sudo = (
            request.env["payment.provider"].sudo().browse(kwargs.get("provider_id"))
        )
        payment_method_sudo = (
            request.env["payment.method"].sudo().browse(kwargs.get("payment_method_id"))
        )
        currency = request.env["res.currency"].browse(kwargs.get("currency_id"))
        options = provider_sudo._get_document_installment_options(
            payment_method_sudo, kwargs.get("amount"), currency, **documents
        )
        option = next(
            (opt for opt in options if opt["installments"] == installments), None
        )
        if not option:
            raise ValidationError(
                _(
                    "Paying in %(count)s installments is not available for this "
                    "payment.",
                    count=installments,
                )
            )
        return option
