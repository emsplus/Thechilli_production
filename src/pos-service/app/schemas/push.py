"""Web Push (docs/BILL_NOTIFICATIONS.md)."""
from pydantic import BaseModel, Field


class PushKeys(BaseModel):
    p256dh: str = Field(max_length=255)
    auth: str = Field(max_length=255)


class PushSubscribeIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: PushKeys
    user_agent: str | None = Field(default=None, max_length=255)


class PushUnsubscribeIn(BaseModel):
    endpoint: str = Field(max_length=1000)


class VapidPublicKeyOut(BaseModel):
    # "" when this server has no VAPID keys configured -- the client then knows not to offer push at all.
    public_key: str
