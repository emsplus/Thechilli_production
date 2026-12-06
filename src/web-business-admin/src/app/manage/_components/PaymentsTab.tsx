"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, KeyRound, Save } from "lucide-react";
import { Badge, Button, Input, Notice, Select } from "@chilli/ui";
import { Card, CardHeader, Skeleton, toast } from "@/components/ui";
import { api, ApiError, type ProviderAccountIn, type ProviderAccountOut } from "@/lib/api";
import { useCan } from "@/lib/useRole";
import { copy } from "./OrderLinkCard";

const ENV_NAME = /^[A-Z][A-Z0-9_]+$/;
const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? (e.status === 0 ? "No connection. Try again when online." : e.message) : fallback);

interface FormState { key_id_ref: string; key_secret_ref: string; webhook_secret_ref: string }
const EMPTY: FormState = { key_id_ref: "", key_secret_ref: "", webhook_secret_ref: "" };

/**
 * Manage > Online payments (owner-only, permission payments.setup): lets the restaurant register its OWN Razorpay account
 * so customers can pay online (UPI / payment link). This is entirely separate from Chilli's own platform billing/recharge
 * Razorpay flow (components/billing/recharge.tsx, lib/billing.ts) - that one tops up the restaurant's Chilli balance and
 * must not be touched here.
 *
 * The three fields below are NOT secret values: they are the NAMES of environment variables already set on the server,
 * which is where the real Razorpay key id / key secret / webhook secret live. pos-service never accepts or stores a raw
 * secret here (app/schemas/online_payments.py ProviderAccountIn/Out, app/api/v1/online_payments.py).
 */
export function PaymentsTab() {
  const { can, ready } = useCan();
  const [account, setAccount] = useState<ProviderAccountOut | null | undefined>(undefined); // undefined = loading
  const [err, setErr] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY);
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const acc = await api.providerAccount();
      setAccount(acc);
      setForm(acc ? { key_id_ref: acc.key_id_ref, key_secret_ref: acc.key_secret_ref, webhook_secret_ref: acc.webhook_secret_ref } : EMPTY);
      setErr(null);
    } catch (e) { setErr(errText(e, "Could not load payment gateway settings")); }
  }, []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  const canEdit = ready && can("payments.setup");

  const fieldError = (v: string): string | undefined => {
    if (!v.trim()) return "Required";
    if (!ENV_NAME.test(v.trim())) return "Must look like an environment variable name, e.g. RAZORPAY_KEY_ID (capital letters, digits, underscore, starting with a letter)";
    return undefined;
  };
  const errors = { key_id_ref: fieldError(form.key_id_ref), key_secret_ref: fieldError(form.key_secret_ref), webhook_secret_ref: fieldError(form.webhook_secret_ref) };
  const hasErrors = Object.values(errors).some(Boolean);

  async function save() {
    if (hasErrors) return;
    setSaving(true); setSaveErr(null);
    try {
      const body: ProviderAccountIn = { provider: "razorpay", key_id_ref: form.key_id_ref.trim(), key_secret_ref: form.key_secret_ref.trim(), webhook_secret_ref: form.webhook_secret_ref.trim() };
      const acc = await api.setProviderAccount(body);
      setAccount(acc);
      setForm({ key_id_ref: acc.key_id_ref, key_secret_ref: acc.key_secret_ref, webhook_secret_ref: acc.webhook_secret_ref });
      toast.success("Payment gateway settings saved");
    } catch (e) { setSaveErr(errText(e, "Could not save")); } finally { setSaving(false); }
  }

  if (!ready) return <div role="status" aria-label="Loading"><Skeleton className="h-64 rounded-2xl" /></div>;

  if (!canEdit) {
    return (
      <Notice tone="info" title="Online payments">
        Only the owner (or someone with &quot;Set up payment provider&quot; permission) can see and change these settings.
      </Notice>
    );
  }

  if (err && account === undefined) return <Notice tone="danger" title="Online payments" action={<Button size="sm" onClick={() => void load()}>Retry</Button>}>{err}</Notice>;
  if (account === undefined) return <div role="status" aria-label="Loading"><Skeleton className="h-64 rounded-2xl" /></div>;

  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Card>
        <CardHeader title="Payment gateway" description="Register your own Razorpay account so customers can pay bills online (UPI, payment link). This is separate from your Chilli account balance / recharge." />
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <Select label="Provider" value="razorpay" disabled hint="Razorpay is the only provider supported right now.">
            <option value="razorpay">Razorpay</option>
          </Select>

          <Notice tone="info">
            These three fields are not your secret values. Each one is the <strong>name of an environment variable</strong> already set up on the server (by support / your hosting) that holds the real Razorpay secret. Do not paste a raw API key or secret here - only the variable&apos;s name, e.g. <code className="font-mono">RAZORPAY_KEY_ID</code>.
          </Notice>

          <Input label="Key ID variable name" placeholder="RAZORPAY_KEY_ID" value={form.key_id_ref}
            onChange={(e) => setForm((f) => ({ ...f, key_id_ref: e.target.value.toUpperCase() }))}
            hint="Name of the environment variable on the server that holds your Razorpay Key ID (not the key itself)."
            error={form.key_id_ref ? errors.key_id_ref : undefined} />

          <Input label="Key secret variable name" placeholder="RAZORPAY_KEY_SECRET" value={form.key_secret_ref}
            onChange={(e) => setForm((f) => ({ ...f, key_secret_ref: e.target.value.toUpperCase() }))}
            hint="Name of the environment variable on the server that holds your Razorpay Key Secret (not the secret itself)."
            error={form.key_secret_ref ? errors.key_secret_ref : undefined} />

          <Input label="Webhook secret variable name" placeholder="RAZORPAY_WEBHOOK_SECRET" value={form.webhook_secret_ref}
            onChange={(e) => setForm((f) => ({ ...f, webhook_secret_ref: e.target.value.toUpperCase() }))}
            hint="Name of the environment variable on the server that holds the webhook signing secret (not the secret itself)."
            error={form.webhook_secret_ref ? errors.webhook_secret_ref : undefined} />

          {saveErr && <Notice tone="danger">{saveErr}</Notice>}

          <Button type="submit" iconStart={<Save />} loading={saving} disabled={saving || hasErrors}>
            {account ? "Save changes" : "Set up Razorpay"}
          </Button>
        </form>
      </Card>

      <Card>
        <CardHeader title="Status" description="What is configured right now, and the webhook URL to paste into your Razorpay dashboard." />
        {!account ? (
          <p className="rounded-xl bg-surface-2 px-4 py-6 text-center text-sm text-fg-muted">Not set up yet. Fill in the form and save to register your Razorpay account.</p>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
              <Badge tone="success"><Check aria-hidden className="size-3.5" />Configured</Badge>
              <span className="inline-flex items-center gap-1"><KeyRound className="size-3.5" aria-hidden />starts with <code className="font-mono">{account.secret_prefix}...</code></span>
            </div>

            <div>
              <div className="mb-1 text-sm font-semibold text-fg">Webhook URL</div>
              <p className="mb-2 text-sm text-fg-muted">Paste this into your Razorpay dashboard&apos;s webhook settings so payment updates reach Chilli.</p>
              {account.webhook_url ? (
                <div className="flex flex-wrap items-center gap-2">
                  <code className="min-w-0 flex-1 basis-64 break-all rounded-xl bg-surface-2 px-3 py-2 text-xs">{account.webhook_url}</code>
                  <Button size="sm" variant="secondary" className="min-h-11" iconStart={<Copy />} onClick={() => void copy(account.webhook_url!, "Webhook URL")}>Copy</Button>
                </div>
              ) : (
                <Notice tone="warning">The server has no public base URL configured yet, so a full webhook URL cannot be shown. Give support this path: <code className="font-mono">{account.webhook_path}</code></Notice>
              )}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
