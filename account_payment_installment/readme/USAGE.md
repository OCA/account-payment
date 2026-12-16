**The plan.** Besides the providers, the plan lists the journals of the card
payments registered by hand. An option can have its interest charged by the
company (here 12x at 10%); such options need the *Interest Account* of the
plan to be offered on invoices.

![Installment plan with journals and interest account](../static/description/plan.png)

**Payment registered by hand.** On an invoice, click *Pay* and choose a journal
of the plan: the wizard asks for the number of installments and the card data
printed on the terminal receipt. Leave *Card Installments* empty for a single
installment.

![Register payment wizard](../static/description/register_wizard.png)

The payment keeps what was chosen. With interest charged by the card issuer
(10x at 8%), the payment keeps the amount of the invoice and *Amount Charged*
shows what the card holder pays to the issuer.

![Payment with interest charged by the issuer](../static/description/payment_issuer.png)

**Interest charged by the company on an invoice.** The invoice is already
posted and is not changed: the customer pays the invoice plus the interest. On
the invoice portal, or on a payment link of the invoice, the selector shows the
total with the interest:

![Installment selector on the invoice portal](../static/description/invoice_selector.png)

Once paid, the invoice shows as paid for its own amount:

![Invoice paid on the portal](../static/description/invoice_paid.png)

The same option chosen in the wizard gives a payment of 1,320.00 for an invoice
of 1,200.00:

![Payment with interest charged by the company](../static/description/payment_interest.png)

Its journal entry receives 1,320.00, settles the 1,200.00 of the invoice and
credits the 120.00 of interest to the interest account of the plan:

![Journal entry of the payment](../static/description/interest_entry.png)

The option is only offered when the whole amount due is paid; a partial
payment keeps the other options.
