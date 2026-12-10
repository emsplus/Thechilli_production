"use client";

import { useEffect, useState } from "react";
import { Clock3 } from "lucide-react";
import { Badge } from "@chilli/ui";
import { useTableAlert } from "@/lib/tableAlert";
import { formatWait } from "@/lib/ticketAge";

/** "42 min" beside the bill: how long this order has been open. For a table it turns red once it passes Manage > Restaurant > Table timing. */
export function OpenTimeBadge({ since, table }: { since: string | null | undefined; table: boolean }) {
  const limit = useTableAlert();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 30_000); return () => clearInterval(id); }, []);
  const t = since ? Date.parse(since) : NaN;
  if (!Number.isFinite(t)) return null;
  const mins = Math.max(0, Math.floor((now - t) / 60_000));
  const long = table && mins >= limit;
  return (
    <span data-testid="open-time" data-long={long ? "" : undefined} title={long ? "Running long" : "Open for"}>
      <Badge tone={long ? "danger" : "neutral"}><Clock3 aria-hidden className="size-3.5" />{formatWait(mins)}{long && <span className="sr-only"> (running long)</span>}</Badge>
    </span>
  );
}
