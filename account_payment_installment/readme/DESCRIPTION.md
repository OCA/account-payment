This module brings the installments to invoices and to the payments of
accounting, whether the customer pays online or on a card terminal that is not
connected to Odoo:

- an installment plan can be linked to journals, so that it serves payments
  registered by hand;
- the payment registration wizard of the invoice asks for the number of
  installments, the acquirer reference (NSU), the authorization code and the
  card brand, when the journal has a plan;
- the payment created for an online transaction inherits what the transaction
  knows;
- an option of the plan can have its interest charged by the company. When a
  posted invoice is paid in full with that option, online or by hand, the
  customer pays the invoice plus the interest: the payment settles the invoice
  and the interest is posted to the interest account of the plan. The invoice
  is not changed.

Interest charged by the card issuer does not go through the company: it is
recorded on the payment for information.

What belongs to the payment transaction (the option charged by the company, the
card data, the surcharge added to the amount on the payment form) lives in
*Payment Installments*; this module is the accounting side of it.
