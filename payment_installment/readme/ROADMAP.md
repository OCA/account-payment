- The interest is not posted to the accounts.
- A saved card (token) is always charged in a single installment.
- The plan is the same for every card brand.
- Port to 19.0: the core of that version validates the amount of the provider
  notification against `tx.amount`. A provider that charges more than the
  amount of the transaction (interest of the card issuer added by the provider,
  recorded in `amount_charged`, as the Mercado Pago glue does) may have the
  notification rejected. The way the amount charged is recorded has to be
  checked against the new validation when porting.
