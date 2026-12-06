"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button, Notice, Select } from "@chilli/ui";
import { useNotify } from "@/lib/useNotify";
import { api } from "@/lib/api";
import { aggregatorApi, AGG_PROVIDERS, type UnmappedItem } from "@/lib/aggregatorApi";
import type { MenuItem, Outlet } from "@/lib/types";
import { errText, ErrorNotice } from "./shared";

/**
 * Two jobs: (1) map external SKUs (seen on an incoming order with no mapping yet, docs: Order.status "needs_mapping")
 * to an internal menu item, so those orders can be accepted; (2) push the restaurant's own menu (name, price,
 * availability) out to the provider with a version stamp (idempotent: re-sending the same version is a no-op).
 */
export function MenuMappingSection() {
  const toast = useNotify();
  const [outlets, setOutlets] = useState<Outlet[]>([]);
  const [items, setItems] = useState<MenuItem[]>([]);
  const [outletId, setOutletId] = useState("");
  const [provider, setProvider] = useState<string>(AGG_PROVIDERS[0]);
  const [rows, setRows] = useState<UnmappedItem[] | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [busyExt, setBusyExt] = useState<string | null>(null);
  const [sync, setSync] = useState<{ busy: boolean; err: string | null; unmapped: string[] | null }>({ busy: false, err: null, unmapped: null });

  useEffect(() => {
    void api.outlets().then((o) => { setOutlets(o); if (o.length === 1) setOutletId(o[0].id); }).catch(() => setOutlets([]));
    void api.items().then(setItems).catch(() => setItems([]));
  }, []);

  const load = useCallback(async () => {
    if (!outletId || !provider) return;
    setRows(null); setLoadErr(null);
    try { setRows(await aggregatorApi.unmappedItems(outletId, provider)); }
    catch (e) { setLoadErr(errText(e, "Could not load unmapped items")); setRows([]); }
  }, [outletId, provider]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  async function mapOne(r: UnmappedItem) {
    const internal = picked[r.external_item_id];
    if (!internal) return;
    setBusyExt(r.external_item_id);
    try {
      const res = await aggregatorApi.mapMenuItem({ outlet_id: outletId, provider, external_item_id: r.external_item_id, internal_item_id: internal });
      toast.success(res.promoted_orders.length ? `Mapped. ${res.promoted_orders.length} order(s) can now be accepted.` : "Mapped");
      void load();
    } catch (e) { toast.error(errText(e, "Could not save the mapping")); } finally { setBusyExt(null); }
  }

  async function syncMenu() {
    if (!outletId || !provider) return;
    setSync({ busy: true, err: null, unmapped: null });
    try {
      const active = items.filter((i) => i.is_active);
      const res = await aggregatorApi.menuSync({
        outlet_id: outletId, provider, version: String(Date.now()),
        items: active.map((i) => ({ internal_item_id: i.id, name: i.name, price_minor: Math.round(Number(i.price) * 100), available: !i.sold_out })),
      });
      setSync({ busy: false, err: null, unmapped: res.unmapped_internal_item_ids });
      toast.success("Menu sync queued");
    } catch (e) { setSync({ busy: false, err: errText(e, "Could not queue the menu sync"), unmapped: null }); }
  }

  return (
    <section aria-label="Menu mapping" className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-56"><Select label="Outlet" value={outletId} onChange={(e) => setOutletId(e.target.value)}>
          <option value="">Choose an outlet</option>
          {outlets.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </Select></div>
        <div className="w-40"><Select label="Provider" value={provider} onChange={(e) => setProvider(e.target.value)}>
          {AGG_PROVIDERS.map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)}</option>)}
        </Select></div>
        <Button iconStart={<RefreshCw />} loading={sync.busy} disabled={!outletId} onClick={() => void syncMenu()}>Sync menu to provider</Button>
      </div>
      <ErrorNotice message={sync.err} />
      {sync.unmapped && sync.unmapped.length > 0 && <Notice tone="warning">{sync.unmapped.length} item(s) have no mapping yet and were skipped from the sync.</Notice>}

      <div>
        <h3 className="mb-2 font-display text-base font-bold text-fg">Items needing a mapping</h3>
        <p className="mb-3 text-sm text-fg-muted">These came in on an order from this outlet and provider with no internal item matched. Map each to continue accepting those orders.</p>
        {loadErr && <ErrorNotice message={loadErr} onRetry={() => void load()} />}
        {!outletId ? <p className="text-sm text-fg-subtle">Choose an outlet to see its unmapped items.</p> : rows === null ? (
          <p className="text-sm text-fg-subtle">Loading…</p>
        ) : rows.length === 0 ? (
          <p className="text-sm text-fg-subtle">Nothing waiting to be mapped.</p>
        ) : (
          <ul className="space-y-2">
            {rows.map((r) => (
              <li key={r.external_item_id} className="flex flex-wrap items-center gap-3 rounded-xl border border-border p-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-fg">{r.name}</p>
                  <p className="tnum text-xs text-fg-muted">SKU {r.external_item_id} · on {r.order_ids.length} order{r.order_ids.length === 1 ? "" : "s"}</p>
                </div>
                <div className="w-64"><Select label="Maps to" value={picked[r.external_item_id] ?? ""} onChange={(e) => setPicked((p) => ({ ...p, [r.external_item_id]: e.target.value }))}>
                  <option value="">Choose a menu item</option>
                  {items.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
                </Select></div>
                <Button variant="primary" loading={busyExt === r.external_item_id} disabled={!picked[r.external_item_id]} onClick={() => void mapOne(r)}>Map</Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
