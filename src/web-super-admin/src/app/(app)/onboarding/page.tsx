"use client";
import { useState } from "react";
import Link from "next/link";
import { Button, Input, Select, Sheet, Table, Textarea, useToast } from "@chilli/ui";
import { api, ApiError } from "@/lib/api";
import type { OnboardingApplication, OnboardingStatus } from "@/lib/api/types";
import { fmtDate, fmtDateTime, titleCase } from "@/lib/format";
import { useCan } from "@/lib/session";
import { useAction, useResource } from "@/lib/useResource";
import { DefList, InlineError, PageHeader, Pager, ReasonDialog, ResourceView, StatusBadge } from "@/components/ui";

const STATUSES: OnboardingStatus[] = ["received", "under_review", "approved", "provisioning", "provisioned", "rejected", "failed"];

export default function OnboardingPage() {
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);
  const [promptOpen, setPromptOpen] = useState(false);
  const res = useResource(() => api.onboarding.list({ status: status || undefined, offset }), `${status}|${offset}`);
  return (
    <>
      <PageHeader title="Onboarding" subtitle="Applications from self-signup, the Partner app and staff intake." />
      {useCan()("onboarding.manage") ? <div><Button onClick={() => setPromptOpen(true)}>Create from a prompt</Button></div> : null}
      {promptOpen ? <PromptCreate onClose={() => setPromptOpen(false)} onCreated={(id) => { setPromptOpen(false); res.reload(); setOpenId(id); }} /> : null}
      <div className="hq-filters">
        <Select label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
          <option value="">All</option>{STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
        </Select>
      </div>
      <ResourceView res={res} isEmpty={(d) => d.items.length === 0} empty={{ title: "No applications", description: status ? "Nothing with this status." : "New signups will show up here.", actionLabel: status ? "Show all" : undefined, onAction: () => setStatus("") }}>
        {(d) => (
          <>
            <Table<OnboardingApplication> caption="Onboarding applications" getKey={(a) => a.id} rows={d.items} columns={[
              { key: "b", header: "Business", render: (a) => <Button size="sm" variant="ghost" onClick={() => setOpenId(a.id)}>{a.business_name}</Button> },
              { key: "c", header: "Contact", render: (a) => a.contact_name }, { key: "src", header: "Source", render: (a) => titleCase(a.source) },
              { key: "p", header: "Plan", render: (a) => a.plan_code ?? "–" }, { key: "s", header: "Status", render: (a) => <StatusBadge value={a.status} /> }, { key: "d", header: "Received", render: (a) => fmtDate(a.created_at) },
            ]} />
            <Pager page={d} onOffset={setOffset} />
          </>
        )}
      </ResourceView>
      {openId ? <Detail id={openId} onClose={() => setOpenId(null)} onChanged={res.reload} /> : null}
    </>
  );
}

function Detail({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const can = useCan();
  const toast = useToast();
  const res = useResource(() => api.onboarding.get(id), id);
  const [reject, setReject] = useState(false);
  const [resend, setResend] = useState(false);
  const step = useAction(async (kind: "review" | "approve" | "provision") => { await api.onboarding[kind](id); toast.show("Updated", "success"); res.reload(); onChanged(); });
  const prov = useAction(async (kind: "retry" | "refresh") => {
    await (kind === "retry" ? api.onboarding.retryProvisioning(id) : api.onboarding.refreshProvisioning(id));
    toast.show(kind === "retry" ? "Retrying provisioning" : "Status refreshed", "success");
    res.reload(); onChanged();
  });
  const a = res.data;
  const manage = can("onboarding.manage");
  const primary = a?.status === "received" ? "review" : a?.status === "under_review" ? "approve" : a?.status === "approved" ? "provision" : null;
  const label = { review: "Start review", approve: "Approve", provision: "Provision" } as const;
  const canResendInvite = a?.provision_state === "owner_invited";
  return (
    <Sheet side="right" open onOpenChange={(o) => !o && onClose()} title={a?.business_name ?? "Application"}
      footer={a && manage ? <>
        {["received", "under_review", "approved", "failed"].includes(a.status) ? <Button variant="danger-soft" onClick={() => setReject(true)}>Reject</Button> : null}
        {a.status === "received" ? <Button onClick={() => void step.run("approve")} loading={step.busy}>Approve now</Button> : null}
        {a.status === "failed" ? <Button loading={prov.busy} onClick={() => void prov.run("retry")}>Retry provisioning</Button> : null}
        {canResendInvite ? <Button loading={prov.busy} onClick={() => void prov.run("refresh")}>Refresh status</Button> : null}
        {canResendInvite ? <Button loading={prov.busy} onClick={() => setResend(true)}>Resend invite</Button> : null}
        {primary ? <Button variant="primary" loading={step.busy} onClick={() => void step.run(primary)}>{label[primary]}</Button> : null}
      </> : undefined}>
      <ResourceView res={res} isEmpty={() => false} empty={{ title: "" }}>
        {(d) => (
          <div className="hq-stack">
            <DefList items={[["Status", <StatusBadge key="s" value={d.status} />], ["Source", titleCase(d.source)], ["Contact", d.contact_name], ["Email", d.email], ["Phone", d.phone], ["Plan", d.plan_code], ["Attempts", String(d.attempts)],
              ["Provisioning", d.provision_state ? <StatusBadge key="ps" value={d.provision_state} /> : "–"],
              ["Owner invited", d.owner_invited_at ? `${fmtDateTime(d.owner_invited_at)}${d.invite_sends ? ` (${d.invite_sends} send${d.invite_sends === 1 ? "" : "s"})` : ""}` : "–"],
              ["Live since", d.live_at ? fmtDateTime(d.live_at) : "–"],
              ["Created tenant", d.tenant_id ? <Link key="t" className="hq-link" href={`/businesses/${d.tenant_id}`}>Open business</Link> : "–"]]} />
            {d.last_error ? <p className="hq-inline-error" role="alert">Last error: {d.last_error}</p> : null}
            {d.reject_reason ? <p className="hq-sub">Rejected: {d.reject_reason}</p> : null}
            <InlineError error={step.error ?? prov.error} />
            <h3 className="hq-card-title">History</h3>
            <ol>{d.events.map((e) => <li key={e.id}>{fmtDateTime(e.created_at ?? e.at)} · {e.from_status ? `${titleCase(e.from_status)} to ` : ""}<strong>{titleCase(e.to_status)}</strong> by {e.actor}{e.note ? ` (${e.note})` : ""}</li>)}</ol>
          </div>
        )}
      </ResourceView>
      {resend ? <ReasonDialog open onOpenChange={(o) => !o && setResend(false)} title="Resend invite" description="Sends the owner a fresh set-password link by email; the previous unused link is voided." confirmLabel="Resend invite" askReason={false} safe
        onConfirm={async (): Promise<ApiError | undefined> => { try { await api.onboarding.resendInvite(id); toast.show("Invite resent", "success"); res.reload(); onChanged(); } catch (e) { return e as ApiError; } }} /> : null}
      {reject ? <ReasonDialog open onOpenChange={(o) => !o && setReject(false)} title="Reject application" description="The applicant is not told automatically. The reason is kept on the record." confirmLabel="Reject"
        onConfirm={async (reason): Promise<ApiError | undefined> => { try { await api.onboarding.reject(id, reason); toast.show("Rejected", "success"); res.reload(); onChanged(); } catch (e) { return e as ApiError; } }} /> : null}
    </Sheet>
  );
}

const FIELDS: [string, string][] = [["business_name", "Business name"], ["contact_name", "Contact name"], ["email", "Email"], ["phone", "Phone"], ["plan_code", "Plan"], ["city", "City"], ["legal_name", "Legal name"], ["gstin", "GSTIN"]];

function PromptCreate({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const toast = useToast();
  const [text, setText] = useState("");
  const [form, setForm] = useState<Record<string, unknown> | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const ask = useAction(async () => { const r = await api.onboarding.draft(text.trim()); setForm(r.application); setNotes([...r.missing.map((m) => `Missing: ${m}`), ...r.warnings]); });
  const save = useAction(async () => { const a = await api.onboarding.create(form ?? {}); toast.show("Application created", "success"); onCreated(a.id); });
  const set = (k: string, v: string) => setForm((f) => ({ ...(f ?? {}), [k]: v || null }));
  const outlets = (form?.outlets as { name: string; city?: string | null }[] | undefined) ?? [];
  return (
    <Sheet side="right" open onOpenChange={(o) => !o && onClose()} title="Create from a prompt" description="Describe the business. Review the form, then it goes through the normal approval steps."
      footer={form ? <Button variant="primary" loading={save.busy} onClick={() => void save.run()}>Create application</Button> : <Button variant="primary" loading={ask.busy} disabled={text.trim().length < 5} onClick={() => void ask.run()}>Make draft</Button>}>
      <div className="hq-stack">
        <Textarea label="Business details" value={text} onChange={(e) => { setText(e.target.value); setForm(null); }} placeholder="Roll Express, Jaipur, Pro plan, owner Rahul 98xxxxxx rahul@x.com, 2 outlets" />
        <InlineError error={ask.error ?? save.error} />
        {form ? <>
          {notes.map((n) => <p key={n} className="hq-sub">{n}</p>)}
          {FIELDS.map(([k, l]) => <Input key={k} label={l} value={String(form[k] ?? "")} onChange={(e) => set(k, e.target.value)} />)}
          <p className="hq-sub">Outlets: {outlets.length ? outlets.map((o) => o.name).join(", ") : "none (a default outlet is created)"}</p>
        </> : null}
      </div>
    </Sheet>
  );
}
