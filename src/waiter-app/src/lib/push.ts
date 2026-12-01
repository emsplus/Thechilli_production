"use client";
import { api } from "./api";

/**
 * Web Push (pos-service docs/FACE_ATTENDANCE.md's sibling, docs/BILL_NOTIFICATIONS.md): "a bill was cut" etc.,
 * delivered by the browser/OS even with this tab closed. Only reaches the web build (components/SwRegister.tsx never
 * registers a service worker in the native/Capacitor shell) -- the native app would need a separate FCM integration
 * for push while fully closed. GET /push/vapid-public-key is 403 for anyone who is not owner/manager, so
 * `pushState()` folds that into "unavailable" the same as a server with no VAPID keys at all.
 */
export type PushState = "unsupported" | "unavailable" | "denied" | "off" | "on";

function toUint8Array(base64url: string): Uint8Array {
  const padded = base64url + "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob(padded.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function supported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export async function pushState(): Promise<PushState> {
  if (!supported()) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  const reg = await navigator.serviceWorker.getRegistration().catch(() => undefined);
  if (!reg) return "unavailable";
  const key = await api.pushVapidPublicKey().catch(() => "");
  if (!key) return "unavailable";
  const sub = await reg.pushManager.getSubscription().catch(() => null);
  return sub ? "on" : "off";
}

export async function enablePush(): Promise<void> {
  if (!supported()) throw new Error("This browser does not support push notifications.");
  const reg = await navigator.serviceWorker.getRegistration();
  if (!reg) throw new Error("Open this app once more (it needs to finish installing) before turning this on.");
  const key = await api.pushVapidPublicKey();
  if (!key) throw new Error("Push notifications are not set up on this server yet.");
  const perm = Notification.permission === "default" ? await Notification.requestPermission() : Notification.permission;
  if (perm !== "granted") throw new Error("Notifications were not allowed. Check this site's notification setting in your browser.");
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toUint8Array(key) as BufferSource });
  const j = sub.toJSON();
  await api.pushSubscribe({ endpoint: j.endpoint!, keys: { p256dh: j.keys!.p256dh, auth: j.keys!.auth }, user_agent: navigator.userAgent.slice(0, 255) });
}

export async function disablePush(): Promise<void> {
  const reg = await navigator.serviceWorker.getRegistration().catch(() => undefined);
  const sub = await reg?.pushManager.getSubscription().catch(() => null);
  if (!sub) return;
  const endpoint = sub.endpoint;
  await sub.unsubscribe().catch(() => {});
  await api.pushUnsubscribe(endpoint).catch(() => {});
}
