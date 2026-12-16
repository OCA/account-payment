This module lets a payer split a card payment into installments, as is usual
in Brazil and in other countries.

It is the provider-independent part of the feature:

- installment plans, per provider and payment method, with the options offered
  (2x, 3x ... 12x), the interest of each option, who pays it and a minimum
  installment amount;
- an installment selector in the payment form (eCommerce checkout, customer
  portal, payment links);
- the number of installments, the interest and the amount charged, stored on
  the payment transaction;
- the card data of the transaction (brand, acquirer reference, authorization
  code), shared with the payments of the modules that need it;
- options whose interest is charged by the company: when a module that knows
  the document being paid (an invoice, a sales order) says it can take the
  interest, the transaction is created for the amount plus the interest.

Sending the number of installments to the gateway is the job of each provider
module.
