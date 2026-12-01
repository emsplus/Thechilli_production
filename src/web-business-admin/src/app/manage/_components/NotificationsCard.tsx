"use client";

import { useEffect, useState } from "react";
import { Notice, Switch } from "@chilli/ui";
import { Card, CardHeader, Skeleton, toast } from "@/components/ui";
import { disablePush, enablePush, pushState, type PushState } from "@/lib/push";

/**
 * Web Push for this browser (pos-service docs/BILL_NOTIFICATIONS.md): "a bill was cut" etc., even with this tab/app
 * closed. Per-browser, not a restaurant-wide setting -- each owner/manager turns it on where they want to be
 * notified. Renders nothing when the browser can't do push at all, or this server has no VAPID keys configured
 * (pushState() folds both into "unavailable") -- there is nothing useful to show either way.
 */
export function NotificationsCard() {
  const [state, setState] = useState<PushState | "loading">("loading");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const load = () => void pushState().then(setState);
  useEffect(load, []);

  if (state === "loading") return <Skeleton className="h-24 rounded-2xl" />;
  if (state === "unsupported" || state === "unavailable") return null;

  async function toggle(on: boolean) {
    setErr(null); setBusy(true);
    try {
      if (on) { await enablePush(); toast.success("Notifications are on for this browser."); }
      else { await disablePush(); toast.success("Notifications are off for this browser."); }
      load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Could not change this."); }
    finally { setBusy(false); }
  }

  return (
    <Card data-testid="notifications-card">
      <CardHeader title="Notifications" description="Get notified on this device when a bill is cut, even if the app is closed." />
      {err && <Notice tone="danger" className="mb-3">{err}</Notice>}
      {state === "denied" ? (
        <Notice tone="warning">Notifications are blocked for this site. Allow them in your browser&apos;s site settings, then reload this page.</Notice>
      ) : (
        <Switch label="Bill notifications" hint="Only for this browser; set it up again on any other phone or computer you use." checked={state === "on"} disabled={busy} onChange={(e) => void toggle(e.target.checked)} />
      )}
    </Card>
  );
}
