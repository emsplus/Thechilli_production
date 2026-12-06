"use client";

import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { Badge, Button, Dialog, Input, Notice, Select } from "@chilli/ui";
import { DataTable, type DataColumn } from "@chilli/ui/data";
import { useNotify } from "@/lib/useNotify";
import { api } from "@/lib/api";
import { aggregatorApi, AGG_PROVIDERS, type StoreMapping } from "@/lib/aggregatorApi";
import type { Outlet } from "@/lib/types";
import { errText, ErrorNotice, Gate, useSection } from "./shared";

export function StoreMappingsSection() {
  const toast = useNotify();
  const { state, reload } = useSection(() => aggregatorApi.storeMappings());
  const [outlets, setOutlets] = useState<Outlet[]>([]);
  const [form, setForm] = useState(false);

  useEffect(() => { void api.outlets().then(setOutlets).catch(() => setOutlets([])); }, []);
  const outletName = (id: string) => outlets.find((o) => o.id === id)?.name ?? id;

  const columns: DataColumn<StoreMapping>[] = [
    { key: "outlet", header: "Outlet", sortValue: (m) => outletName(m.outlet_id), render: (m) => outletName(m.outlet_id) },
    { key: "provider", header: "Provider", sortValue: (m) => m.provider, render: (m) => <span className="capitalize">{m.provider}</span> },
    { key: "store", header: "Provider store id", sortValue: (m) => m.external_store_id, render: (m) => <span className="tnum">{m.external_store_id}</span> },
    { key: "status", header: "Status", render: (m) => (
      <span className="flex flex-wrap items-center gap-1">
        <Badge tone={m.active ? "success" : "neutral"}>{m.active ? "Active" : "Inactive"}</Badge>
        <Badge tone={m.verified ? "success" : "warning"}>{m.verified ? "Verified" : "Awaiting verification"}</Badge>
      </span>
    ) },
    { key: "webhook", header: "Webhook path", render: (m) => <span className="tnum text-xs text-fg-muted">{m.webhook_path}</span> },
    { key: "code", header: "Verification code", render: (m) => m.verification_code ? <span className="tnum text-xs">{m.verification_code}</span> : <span className="text-fg-subtle">—</span> },
  ];

  return (
    <section aria-label="Store mappings">
      <div className="mb-3 flex items-center justify-between gap-3">
        <p className="text-sm text-fg-muted">Link each outlet to its Swiggy / Zomato store id. The provider must confirm ownership (sending back the verification code, signed with the store&apos;s own webhook secret) before orders are accepted.</p>
        <Button variant="primary" iconStart={<Plus />} onClick={() => setForm(true)}>Add mapping</Button>
      </div>
      <Gate state={state} reload={() => void reload()}>
        {(rows) => (
          <DataTable caption="Store mappings" columns={columns} rows={rows} getKey={(m) => m.id} exportName="aggregator-store-mappings"
            empty={<div className="py-8 text-center"><p className="font-semibold text-fg">No store mapped yet</p><p className="mt-1 text-sm text-fg-muted">Add one to start receiving orders from a marketplace.</p></div>} />
        )}
      </Gate>
      <NewMapping open={form} outlets={outlets} onClose={() => setForm(false)} onSaved={() => { setForm(false); toast.success("Store mapping created"); void reload(); }} />
    </section>
  );
}

function NewMapping({ open, outlets, onClose, onSaved }: { open: boolean; outlets: Outlet[]; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ outlet_id: "", provider: AGG_PROVIDERS[0] as string, external_store_id: "", webhook_secret_ref: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const up = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }));

  async function save() {
    if (!f.outlet_id || !f.provider || !f.external_store_id.trim() || !f.webhook_secret_ref.trim()) { setErr("Fill in every field."); return; }
    setBusy(true); setErr(null);
    try {
      await aggregatorApi.createStoreMapping({ outlet_id: f.outlet_id, provider: f.provider, external_store_id: f.external_store_id.trim(), webhook_secret_ref: f.webhook_secret_ref.trim() });
      setF({ outlet_id: "", provider: AGG_PROVIDERS[0], external_store_id: "", webhook_secret_ref: "" });
      onSaved();
    } catch (e) { setErr(errText(e, "Could not save the mapping")); } finally { setBusy(false); }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o && !busy) onClose(); }} title="Add store mapping"
      description="The webhook secret reference is the NAME of an environment variable already set on the server (never the secret itself)."
      footer={<><Button onClick={onClose} disabled={busy}>Cancel</Button><Button variant="primary" loading={busy} onClick={() => void save()}>Save</Button></>}>
      <div className="space-y-3 pb-3">
        <ErrorNotice message={err} />
        <Select label="Outlet" value={f.outlet_id} onChange={(e) => up({ outlet_id: e.target.value })}>
          <option value="">Choose an outlet</option>
          {outlets.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </Select>
        <Select label="Provider" value={f.provider} onChange={(e) => up({ provider: e.target.value })}>
          {AGG_PROVIDERS.map((p) => <option key={p} value={p} className="capitalize">{p[0].toUpperCase() + p.slice(1)}</option>)}
        </Select>
        <Input label="Provider store id" placeholder="The restaurant id Swiggy / Zomato assigned" value={f.external_store_id} onChange={(e) => up({ external_store_id: e.target.value })} />
        <Input label="Webhook secret reference" placeholder="AGG_SECRET_<TENANT>__SWIGGY_MAIN" value={f.webhook_secret_ref} onChange={(e) => up({ webhook_secret_ref: e.target.value })} />
        <Notice tone="info">After saving, the provider&apos;s dashboard needs the webhook URL shown in this table and must send back the verification code to prove it owns the store.</Notice>
      </div>
    </Dialog>
  );
}
