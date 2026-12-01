"""Web Push (docs/BILL_NOTIFICATIONS.md). Subscribing / unsubscribing needs push.subscribe (owner, manager): this is
an "admin gets notified" feature, not something every waiter's phone should register for."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, require_perm
from app.core.db import get_db
from app.schemas.push import PushSubscribeIn, PushUnsubscribeIn, VapidPublicKeyOut
from app.services import push as svc

router = APIRouter(tags=["push"])
SUBSCRIBE = require_perm(P.PUSH_SUBSCRIBE)


@router.get("/push/vapid-public-key", response_model=VapidPublicKeyOut)
def vapid_public_key(p: Principal = Depends(SUBSCRIBE)):
    """`public_key: ""` means this server has no VAPID keys configured -- the client should not offer push at all."""
    return svc.vapid_public_key()


@router.post("/push/subscribe", status_code=204)
def subscribe(data: PushSubscribeIn, p: Principal = Depends(SUBSCRIBE), db: Session = Depends(get_db)):
    """Registers (or re-targets, if this browser was already subscribed under a different sign-in) this browser for
    push. Idempotent: the same endpoint sent again just updates who it belongs to."""
    svc.subscribe(db, p, data)


@router.post("/push/unsubscribe", status_code=204)
def unsubscribe(data: PushUnsubscribeIn, p: Principal = Depends(SUBSCRIBE), db: Session = Depends(get_db)):
    svc.unsubscribe(db, p, data.endpoint)
