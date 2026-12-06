# Super Admin: restaurant sales and "clean test data"

platform-core (Super Admin) reaches a restaurant's POS only through the service channel `/internal/provision/*` (X-Provision-Key).

* `GET /tenants/{ref}/sales?start&end` (platform-core, `tenants.read`) -> pos-service `GET /internal/provision/tenants/{id}/sales`
  (scope `provision.read`): bills, sales, tax, average bill, unpaid bills, per day, 10 best sellers, payment methods, outlets. Active
  bills only (voided / superseded are not sales); days are the restaurant's local days; max 366 days.
* `GET /tenants/{ref}/orders?start&end` (platform-core, `tenants.reset_data`) -> pos-service `GET .../orders` (scope `provision.read`): the orders
  with their bill (invoice, total, paid), newest first, for choosing.
* `POST /tenants/{ref}/orders/delete` (platform-core, permission `tenants.reset_data` = **super_admin only**, step-up second factor)
  -> pos-service `POST .../orders/delete` (scope `provision.reset`). Body: `order_ids` (1-200), the restaurant's exact name, a reason.
  Deletes ONLY the chosen orders and what hangs on them: bills (and corrections), bill lines, payments, refunds, online payments,
  udhaar tags, KOTs, print jobs, WhatsApp / usage rows; one transaction; other orders untouched.
  * Counters: the KOT counter goes back to the highest remaining KOT of the outlet; the invoice counter to the highest remaining invoice
    of that financial year, so deleting the NEWEST bills frees their numbers. A bill deleted from the middle leaves a gap (gap-free
    numbering cannot be restored without renumbering invoices).
  * Refused (409) when a chosen bill is inside a closed Z report (a frozen record) or when another order was merged into it.
  * Stock that the sale used is not returned (fix with a stock count).
* **Switched off by default**: `provision.reset` is not in pos-service's default `PROVISION_KEY_SCOPES`
  (`provision.create,provision.read`). To allow it, add `provision.reset` to `PROVISION_KEY_SCOPES` on that stack on purpose.
  Take a database backup first: the delete cannot be undone.
