# Udhaar / Khata (customer credit)

A bill can be left **on a customer's khata** instead of being paid. It stays an ordinary, **unpaid** bill (so the Z report keeps
showing it as "billed, not yet paid" and nothing about payments, invoice numbers or reconciliation changes). The only addition is
`bill_credits` (bill -> customer who owes it, RLS tenant table, revision e5f7a9b1c3d4).

* `POST /api/v1/credit/bills/{bill_id}` `{customer_id | name + phone, note?}` (`payments.record`): name AND a 10-digit mobile are
  required (that is who is asked to pay). Idempotent for the same customer; 409 if already on another customer's khata or fully paid.
* `GET /api/v1/credit/customers`: who owes what (balance, bills, oldest date). Settled customers drop off the list.
* `GET /api/v1/credit/customers/{id}/statement?start&end`: date by date, every bill with its items, payments and what is still due.
* `POST /api/v1/credit/customers/{id}/collect` `{idempotency_key, method: cash|card|upi|other, amount}`: applies the money to the
  customer's unpaid khata bills, oldest first, as ordinary payments (one deterministic idempotency key per bill, so a retry never
  double-pays). 409 when more than owed.
* A bill on khata no longer holds its table (`order_rules._unpaid_billed`).
* UI: PaySheet "Udhaar (khata)" button (counter and Orders), Manage > Udhaar / Khata (`/khata`): list, statement, take payment with a UPI QR.

Not built yet: a credit limit per customer, reminders (WhatsApp/SMS), a Super Admin on/off switch for the module.
