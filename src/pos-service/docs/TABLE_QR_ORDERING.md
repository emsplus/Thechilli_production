# Customer self-ordering via table QR

A table's existing QR code (`/m/{token}`, pos-service docs/TABLE_QR_REVIEWS.md) becomes an ordering page when the
owner turns it on: the guest picks dishes, gives an optional name/phone, and the order goes straight to the kitchen
(KOT) -- no login, no app install. Payment stays at the counter; there is no online checkout in v1.

## Turning it on

`PUT /api/v1/table-qr/settings {"ordering_enabled": true}` (owner/manager, `settings.manage`). Off by default. Only
a **table-bound** QR offers ordering — the restaurant-wide ("general") code stays view-only even when the setting is
on, since there is no table to attach an order to.

## How a guest order is built

1. `GET /table-qr/public/menu/{token}` now also returns each item's and variant's real id, and `ordering_enabled`
   (true only for a table token with the setting on).
2. `POST /table-qr/public/order/{token}` `{guest_name?, guest_phone?, note?, lines: [{item_id, variant_id?,
   quantity}]}` — placed AND sent to the kitchen in one step (no separate "send to kitchen" button; a guest has no
   KOT screen to hold items back on). Server-side validation (item ownership, active/sold-out, pricing) is the exact
   same code path a staff order goes through (`services/orders.create_order` / `add_lines` / `send_kot`) — nothing
   about pricing or availability is re-implemented or trusted from the client.
3. A second scan at the same table while an order is still open there **adds to it** (`add_lines`), the same way a
   waiter sends a second round, rather than being refused as a conflicting second order.
4. Rate-limited per table and per (IP, table) — `TABLE_QR_ORDER_PER_TABLE_PER_HOUR` / `TABLE_QR_ORDER_PER_IP_TABLE_PER_HOUR` —
   same `abuse.throttle` mechanism as reviews.

## Attribution (no login, so who is `created_by`?)

Every restaurant gets one lazily-created, permanently inactive "Customer self-order (QR)" user
(`services/table_qr._system_user`): a real row so `Order.created_by` has somewhere to point, but it can never sign
in (random unusable password, `is_active=false`). The order is placed with a `Principal` built directly in code,
holding only the two permissions actually needed (`orders.create`, `kot.send`) — not the full waiter role's
permission set.

A phone number given at checkout becomes (or updates) a real `Customer` row, so repeat guests show up in CRM. A name
given without a phone is **not** written to CRM (too little to identify anyone reliably) — it goes into the order's
own note instead, so staff still see it.

## Frontend

`app/assets/table_qr/menu.html` / `menu.js` / `tq.css`: the same page that already serves the view-only menu gets a
+/- stepper on every orderable price point when `ordering_enabled` is true, a sticky cart bar, a full-page checkout
(name/phone, "Send to the kitchen"), and a confirmation screen with an "Order more" button that resets every stepper
back to zero. Plain JS, no framework, same strict CSP as the rest of the table-QR pages (`script-src 'self'`, no
inline anything). Verified with a real headless Chrome run end to end: add to cart -> checkout -> submit -> the order
landed in `GET /orders` with status `sent_to_kitchen` and the right table/items, and the phone number created a real
CRM customer.

## What v1 does not do

- No online payment — the whole point of v1 is "skip the staff for ordering", not "skip the counter for payment".
- No modifier-group choice UI — an item with modifier groups gets its default options applied automatically (same
  fallback every other client uses when it sends no `modifiers`), not a picker.
- No per-table "is someone already using this" indicator, no live order status for the guest (no "your dosa is being
  made" screen) — the confirmation is one-shot ("sent to the kitchen"), not a tracked ticket.
- No delete for the synthetic self-order user, and no admin UI to turn ordering on/off (owner does it via the API
  directly, or whatever future Manage > Table QR screen exposes it — not built in this pass).
