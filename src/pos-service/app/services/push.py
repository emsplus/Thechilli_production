"""Web Push (docs/BILL_NOTIFICATIONS.md): owner/manager browser notifications, e.g. "a bill was cut", delivered even
with the app/PWA closed. One VAPID keypair for the whole backend (settings.vapid_*); empty = push quietly does
nothing anywhere (subscribe is a 503, send is a no-op) -- a server without keys configured just has no push feature.

Recipients are every PushSubscription row of the restaurant, not a fresh permission check at send time: only
push.subscribe holders (owner, manager) can ever create one (app/api/v1/push.py), so the subscriptions table is
already the right audience. A subscription that the browser itself dropped (uninstalled, cleared site data) answers
404/410 and is deleted here, so the table self-cleans without a separate job."""
import json
import logging
import uuid

from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.push import PushSubscription
from app.schemas.push import PushSubscribeIn, VapidPublicKeyOut

log = logging.getLogger("app.push")


def configured() -> bool:
    return bool(settings.vapid_public_key and settings.vapid_private_key_pem.get_secret_value())


def vapid_public_key() -> VapidPublicKeyOut:
    return VapidPublicKeyOut(public_key=settings.vapid_public_key if configured() else "")


def subscribe(db: Session, p, data: PushSubscribeIn) -> None:
    existing = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == data.endpoint))
    if existing:
        existing.restaurant_id, existing.user_id = p.restaurant_id, p.user_id
        existing.p256dh, existing.auth, existing.user_agent = data.keys.p256dh, data.keys.auth, data.user_agent
    else:
        db.add(PushSubscription(restaurant_id=p.restaurant_id, user_id=p.user_id, endpoint=data.endpoint,
                                p256dh=data.keys.p256dh, auth=data.keys.auth, user_agent=data.user_agent))
    db.commit()


def unsubscribe(db: Session, p, endpoint: str) -> None:
    db.execute(PushSubscription.__table__.delete().where(PushSubscription.restaurant_id == p.restaurant_id, PushSubscription.endpoint == endpoint))
    db.commit()


def notify_restaurant(db: Session, restaurant_id: uuid.UUID, title: str, body: str, data: dict | None = None) -> None:
    """Best-effort: a dead subscription or a webpush error never raises -- this must not be able to fail the caller's
    own request (bill finalize, say) just because someone's browser notification could not be delivered."""
    if not configured():
        return
    subs = db.scalars(select(PushSubscription).where(PushSubscription.restaurant_id == restaurant_id)).all()
    if not subs:
        return
    payload = json.dumps({"title": title, "body": body, "data": data or {}})
    dead: list[uuid.UUID] = []
    for s in subs:
        try:
            webpush(
                subscription_info={"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}},
                data=payload,
                vapid_private_key=settings.vapid_private_key_pem.get_secret_value(),
                vapid_claims={"sub": settings.vapid_subject},
            )
        except WebPushException as e:
            status = e.response.status_code if e.response is not None else None
            if status in (404, 410):
                dead.append(s.id)
            else:
                log.warning("push delivery failed (status=%s): %s", status, e)
        except Exception as e:  # noqa: BLE001 -- one bad subscription must not stop the rest, or the caller's request
            log.warning("push delivery failed: %s", e)
    if dead:
        db.execute(PushSubscription.__table__.delete().where(PushSubscription.id.in_(dead)))
        db.commit()
