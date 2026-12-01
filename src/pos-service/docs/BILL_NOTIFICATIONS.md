# Bill-cut notifications (Web Push v1)

When a bill is finalized (`services/billing.py` `finalize_bill`), the restaurant's owner/manager get a browser/PWA
push notification ("Bill cut — Table 4 · ₹567.00 · INV-7"), delivered by the browser/OS even with the app fully
closed. Covers web-business-admin (installed as a PWA or opened in a browser) and waiter-app's own web build.

## Setup (one VAPID keypair per backend deployment, not per restaurant)

Push needs a VAPID keypair configured on the server; without it the feature quietly does nothing (`/push/*` behaves
as if it doesn't exist — `vapid-public-key` returns `""`, `subscribe` is a no-op dead end since no client would call
it). Generate one and set it in the server's environment:

```python
from py_vapid import Vapid02
from cryptography.hazmat.primitives import serialization
import base64
v = Vapid02(); v.generate_keys()
raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
print("VAPID_PUBLIC_KEY=" + base64.urlsafe_b64encode(raw).decode().rstrip("="))
print("VAPID_PRIVATE_KEY_PEM follows (store as one secret, keep the PEM's own newlines)")
print(v.private_pem().decode())
```

Set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY_PEM` and (optionally) `VAPID_SUBJECT` (a `mailto:` address the push
services may contact about delivery problems; default `mailto:ops@thechilli.ai`) in the backend's `.env`. Same keys
across local/UAT/Prod would work but is not required; a fresh pair per environment is fine (they're never
restaurant-specific) — a subscription recorded under one keypair is pointless once rotated, so rotating keys means
everyone's browser subscription silently stops working until they revisit the Notifications toggle and turn it on
again (push delivery then 403s... actually fails at the push service with a key mismatch, not from pos-service; this
shows up as every subscription going "dead" the next time a bill fires, which this feature's own cleanup — see
below — then deletes for you without anyone needing to notice).

## How it works

- `GET /push/vapid-public-key` — the public key (empty string = push not available: not configured, or this role
  cannot subscribe).
- `POST /push/subscribe` / `POST /push/unsubscribe` — register/remove this browser's push subscription. Needs
  `push.subscribe` (owner, manager only — this is an "admin gets notified" feature).
- `services/push.notify_restaurant(db, restaurant_id, title, body, data)` — sends to every subscription of the
  restaurant. Called from `billing._notify_bill_finalized` right after a bill is finalized. Best-effort: a delivery
  failure (dead subscription, push service unreachable) never raises, so it cannot turn a successful bill into a
  failed request.
- A subscription the push service reports as gone (404/410 — the browser uninstalled the PWA, cleared site data,
  etc.) is deleted automatically on the next send attempt. No separate cleanup job.

## Frontend

- **web-business-admin**: `src/lib/push.ts` (subscribe/unsubscribe/state), `src/app/manage/_components/NotificationsCard.tsx`
  (the toggle, in the Restaurant settings tab), `public/sw.js` (`push` / `notificationclick` listeners). Service
  worker is only registered in production (`components/SyncProvider.tsx`), so push only works in a deployed build,
  not `next dev`.
- **waiter-app**: same shape, `src/lib/push.ts`, the toggle in More > Security, `public/sw.js`. **Only reaches the
  web build** — `components/SwRegister.tsx` never registers a service worker inside the native/Capacitor shell
  (`isNative()` check), so a person using the installed Android/iOS app (not a browser tab or home-screen PWA) will
  not get these. A fully native "closed app" push for that shell would need Firebase Cloud Messaging via Capacitor's
  own Push Notifications plugin — a separate integration requiring a Firebase project (and APNs certificates for
  iOS), not built here.

## What this is not

- Not a general notification center: v1 is bill-finalized only. Extending `notify_restaurant`'s callers to other
  events (a refund, a void, low stock) is straightforward — same function, a different title/body/data — but none
  of those are wired up yet.
- Not per-event-type opt-out: the toggle is all-or-nothing per browser. Someone who wants bill notifications but not
  some other future notification type would need that distinction added later.
