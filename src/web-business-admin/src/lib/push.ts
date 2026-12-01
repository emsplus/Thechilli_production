"use client";
import { api } from "@/lib/api";

/**
 * Web Push (pos-service docs/BILL_NOTIFICATIONS.md): "a bill was cut" etc., delivered by the browser/OS even with
 * this app fully closed -- unlike the sync queue's own polling, this needs the service worker's own `push` /
 * `notificationclick` handlers (public/sw.js) and only runs in the production build where the service worker is
 * registered (components/SyncProvider.tsx). GET /push/vapid-public-key is 403 for anyone who is not owner/manager
 * (push.subscribe), so `available()` doubles as "is this role allowed to turn it on".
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

/** Current state, without prompting for permission. */
export async function pushState(): Promise<PushState> {
  if (!supported()) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  const reg = await navigator.serviceWorker.getRegistration().catch(() => undefined);
  if (!reg) return "unavailable"; // no service worker (dev build, or it has not registered yet)
  const key = await api.pushVapidPublicKey().catch(() => "");
  if (!key) return "unavailable"; // server has no VAPID keys, or this role cannot subscribe (403)
  const sub = await reg.pushManager.getSubscription().catch(() => null);
  return sub ? "on" : "off";
}

/** Asks for permission (if needed) and subscribes this browser. Throws a plain Error with a message fit to show. */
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
