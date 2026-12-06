"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Button, ErrorState, Notice, Skeleton } from "@chilli/ui";
import { ApiError } from "@/lib/api";
import { isMissing } from "@/lib/aggregatorApi";

export const errText = (e: unknown, fb: string) => (e instanceof ApiError ? e.message : fb);

export type Load<T> = { status: "loading" } | { status: "ready"; data: T } | { status: "error"; message: string } | { status: "missing" };

/** Loads one section's data. 404/405/501 (the server has no `/aggregator/*` route wired yet) -> "missing" (the section
 *  hides instead of showing a scary error); anything else -> "error" with a retry. */
export function useSection<T>(fetcher: () => Promise<T>, deps: readonly unknown[] = []): { state: Load<T>; reload: () => Promise<void> } {
  const [state, setState] = useState<Load<T>>({ status: "loading" });
  const seq = useRef(0);
  // The caller names the dependencies that should refetch (like useEffect deps), so the list is not a literal here.
  // eslint-disable-next-line react-hooks/exhaustive-deps, react-hooks/use-memo
  const run = useCallback(fetcher, deps);
  const reload = useCallback(async () => {
    const mine = ++seq.current;
    try { const data = await run(); if (mine === seq.current) setState({ status: "ready", data }); }
    catch (e) { if (mine === seq.current) setState(isMissing(e) ? { status: "missing" } : { status: "error", message: errText(e, "Could not load") }); }
  }, [run]);
  useEffect(() => { void Promise.resolve().then(reload); }, [reload]);
  return { state, reload };
}

/** Skeleton while loading, a danger notice with Retry on error, a quiet note when the server has no route for this yet. */
export function Gate<T>({ state, reload, children, rows = 4 }: { state: Load<T>; reload: () => void; children: (data: T) => ReactNode; rows?: number }) {
  if (state.status === "loading") return <div role="status" aria-busy="true"><span className="ch-sr-only">Loading…</span><div className="space-y-2">{Array.from({ length: rows }, (_, i) => <Skeleton key={i} height={44} />)}</div></div>;
  if (state.status === "missing") return <Notice tone="info">This server does not have this yet. Ask whoever runs the servers to wire up the aggregator-service connection.</Notice>;
  if (state.status === "error") return <ErrorState title="Could not load" description={state.message} actionLabel="Retry" onAction={reload} />;
  return <>{children(state.data)}</>;
}

export function ErrorNotice({ message, onRetry }: { message: string | null; onRetry?: () => void }) {
  if (!message) return null;
  return <Notice tone="danger" action={onRetry ? <Button size="sm" onClick={onRetry}>Retry</Button> : undefined}>{message}</Notice>;
}

/** Minor units (aggregator-service's `*_minor` money fields, e.g. paise) as a decimal string for display. */
export function minorToDecimal(minor: number): string {
  return (minor / 100).toFixed(2);
}
