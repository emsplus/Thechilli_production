"use client";

import { useState } from "react";
import { Check, X } from "lucide-react";
import { Button } from "@chilli/ui";
import { toast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { AiProposal } from "@/lib/types";

type State = { s: "idle" } | { s: "busy" } | { s: "done"; message: string } | { s: "dismissed" } | { s: "error"; message: string };

function Proposal({ p }: { p: AiProposal }) {
  const [st, setSt] = useState<State>({ s: "idle" });
  async function confirm() {
    if (st.s === "busy") return;
    setSt({ s: "busy" });
    try {
      const r = await api.confirmAiAction(p.kind, p.payload);
      setSt({ s: "done", message: r.message }); toast.success(r.message);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { setSt({ s: "done", message: "Already applied" }); return; }   // a second tab or click got there first
      const message = e instanceof ApiError ? e.message : "Could not save this change. Check your connection and try again.";
      setSt({ s: "error", message });
    }
  }
  return (
    <li className="rounded-xl border border-border bg-surface px-3 py-2.5" data-testid="ai-proposal">
      <p className="text-xs font-semibold uppercase tracking-wide text-fg-subtle">Proposed change</p>
      <p className="mt-0.5 text-sm text-fg">{p.summary}</p>
      {st.s === "done" && <p role="status" className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-success-fg"><Check aria-hidden className="size-4" />{st.message}</p>}
      {st.s === "dismissed" && <p className="mt-2 text-sm text-fg-muted">Dismissed. Nothing was changed.</p>}
      {st.s === "error" && <p role="alert" className="mt-2 text-sm text-danger-fg">{st.message}</p>}
      {(st.s === "idle" || st.s === "busy" || st.s === "error") && (
        <div className="mt-2 flex gap-2">
          <Button size="sm" variant="primary" iconStart={<Check />} loading={st.s === "busy"} onClick={() => void confirm()}>{st.s === "error" ? "Try again" : "Confirm"}</Button>
          <Button size="sm" iconStart={<X />} disabled={st.s === "busy"} onClick={() => setSt({ s: "dismissed" })}>Dismiss</Button>
        </div>
      )}
    </li>
  );
}

/** What the assistant prepared in a reply: each change waits for the user's Confirm; nothing is saved before that. */
export function Proposals({ items }: { items: AiProposal[] }) {
  return <ul className="mt-2 space-y-2" aria-label="Proposed changes">{items.map((p, i) => <Proposal key={`${i}-${String(p.payload.action_id ?? i)}`} p={p} />)}</ul>;
}
