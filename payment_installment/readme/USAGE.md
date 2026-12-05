On the payment form, the payer picks the payment method and then the number of
installments:

![Installment selector on the payment form](../static/description/payment_form.png)

The confirmation page shows how the payment was split:

![Payment confirmation](../static/description/payment_confirmation.png)

The transaction keeps what was chosen:

![Payment transaction](../static/description/payment_transaction.png)

When the interest is paid by the customer, the payer is charged the amount
plus the interest (*Amount Charged*); the amount of the transaction stays the
amount of the document being paid. When it is paid by the company, the option
is shown as interest-free and the interest is recorded on the transaction.

**Interest charged by the company.** An option can have *Interest Charged By*
set to *Company*. It is only offered when a module that knows the document being
paid says the document can take the interest (see *Account Payment Installments*
for invoices and *Sale Payment Installments* for sales orders); the transaction
is then created for the amount plus the interest and `amount_charged` equals
its amount.

**For provider modules**

- set `support_installments` in `_compute_feature_support_fields`;
- read `installments` on the transaction when building the payment request;
- write `installments` and `amount_charged` if the gateway reports other
  values;
- write the card data (`card_brand_id`, `acquirer_reference`,
  `authorization_code`) when the gateway returns it;
- a provider that cannot charge the interest of the company overrides
  `_get_installment_options` to drop those options.
