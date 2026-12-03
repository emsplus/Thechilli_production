/**
 * Phone as a print hub: the same server protocol as the print-hub program (pos-service /print/hub/*: pair, heartbeat, long-poll
 * jobs, result), but the printer is a USB printer plugged into THIS phone (WebUSB, see webusb.ts). Pure logic, no browser APIs:
 * the transport and fetch are injected so it is unit tested.
 *
 * The server hands a hub every queued job of its outlet, whichever printer the job is for, so a phone hub prints ONLY
 * `system` printers (the USB queue) and fails LAN jobs with a clear message instead of dropping them. Run one hub per outlet at a time.
 */

export interface UsbTransport { name: string; write(bytes: Uint8Array): Promise<void> }
export interface HubConfig { server: string; token: string; hubId: string }
export interface HubJob { id: string; printer: { connection: string; system_name: string | null }; payload_b64: string; attempts: number }
export type HubEvent = { kind: "online" } | { kind: "printed"; id: string } | { kind: "failed"; id: string; error: string } | { kind: "error"; error: string } | { kind: "stopped"; reason: string };

/** Job ids already sent to the printer. A `Set` works; the app uses a persisted one so a reload does not print a requeued slip twice. */
export interface SeenJobs { has(id: string): boolean; add(id: string): unknown }

const HEARTBEAT_MS = 15_000;  // the server calls a hub offline after 45 s without a heartbeat
const POLL_WAIT_S = 15;       // so a poll never outlasts that

export class HubHttpError extends Error { constructor(message: string, readonly status: number) { super(message); } }

/** "https://api.x.in/" / "https://api.x.in/api/v1" -> "https://api.x.in" */
export function normalizeServer(url: string): string {
  let u = url.trim();
  if (!u) throw new Error("Server address is empty");
  if (!/^https?:\/\//i.test(u)) u = `https://${u}`;
  return u.replace(/\/+$/, "").replace(/\/api\/v1$/, "");
}

/** Strict base64 -> bytes (throws on garbage, so a damaged slip is never sent to the printer). */
export function b64ToBytes(s: string): Uint8Array {
  const t = s.replace(/\s+/g, "");
  if (!t || t.length % 4 !== 0 || !/^[A-Za-z0-9+/]+={0,2}$/.test(t)) throw new Error("payload_b64 is not valid base64");
  const bin = atob(t);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

type Fetch = typeof fetch;

/** AbortSignal.timeout / .any are missing before Chrome 116 (older Android WebViews): small fallbacks. */
function timeoutSignal(ms: number): AbortSignal {
  if (typeof AbortSignal.timeout === "function") return AbortSignal.timeout(ms);
  const c = new AbortController(); setTimeout(() => c.abort(), ms); return c.signal;
}
function anySignal(list: AbortSignal[]): AbortSignal {
  if (typeof AbortSignal.any === "function") return AbortSignal.any(list);
  const c = new AbortController();
  for (const s of list) { if (s.aborted) { c.abort(); break; } s.addEventListener("abort", () => c.abort(), { once: true }); }
  return c.signal;
}

async function call<T>(f: Fetch, url: string, o: { method?: string; token?: string; body?: unknown; timeoutMs?: number; signal?: AbortSignal }): Promise<T | null> {
  const signals: AbortSignal[] = [timeoutSignal(o.timeoutMs ?? 15_000)];
  if (o.signal) signals.push(o.signal);
  let res: Response;
  try {
    res = await f(url, {
      method: o.method ?? "GET",
      headers: { "content-type": "application/json", accept: "application/json", ...(o.token ? { authorization: `Bearer ${o.token}` } : {}) },
      body: o.body === undefined ? undefined : JSON.stringify(o.body),
      signal: anySignal(signals),
    });
  } catch (e) {
    throw new HubHttpError(`network error: ${e instanceof Error ? e.message : String(e)}`, 0);
  }
  if (!res.ok) {
    let detail = "";
    try { detail = (await res.text()).slice(0, 200); } catch { /* ignore */ }
    throw new HubHttpError(`HTTP ${res.status} ${detail}`.trim(), res.status);
  }
  if (res.status === 204) return null;
  try { return (await res.json()) as T; } catch { return null; }
}

/** One-time pairing with the 10-character code from Manage > Printers > Add print hub. */
export async function pairHub(f: Fetch, server: string, code: string, name = "Phone (USB)", os = "android-web", version = "web-1"): Promise<HubConfig> {
  const base = normalizeServer(server);
  const out = await call<{ token: string; hub_id: string }>(f, `${base}/api/v1/print/hub/pair`, { method: "POST", body: { code: code.trim(), name, os, version } });
  if (!out?.token) throw new Error("The server did not return a hub token");
  return { server: base, token: out.token, hubId: out.hub_id };
}

export interface HubDeps {
  cfg: HubConfig;
  transport: UsbTransport;
  fetchImpl?: Fetch;
  onEvent?: (e: HubEvent) => void;
  /** Job ids already sent to the printer (a requeued job is not printed twice). Defaults to an in-memory set. */
  seen?: SeenJobs;
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
}

const defaultSleep = (ms: number, signal: AbortSignal) => new Promise<void>((res) => {
  const t = setTimeout(res, ms);
  signal.addEventListener("abort", () => { clearTimeout(t); res(); }, { once: true });
});

/** Runs until `signal` aborts. Resolves when stopped; network/server errors back off (1 s up to 30 s) and never end the loop. */
export async function runUsbHub(d: HubDeps, signal: AbortSignal): Promise<void> {
  const f = d.fetchImpl ?? fetch;
  const emit = d.onEvent ?? (() => undefined);
  const seen = d.seen ?? new Set<string>();
  const sleep = d.sleep ?? defaultSleep;
  const api = `${d.cfg.server}/api/v1/print/hub`;
  const token = d.cfg.token;
  let lastBeat = 0;
  let backoff = 1000;

  const beat = async () => {
    await call(f, `${api}/heartbeat`, { method: "POST", token, signal, body: { version: "web-1", os: "android-web", system_printers: [d.transport.name], printer_status: { [d.transport.name]: "online" } } });
    lastBeat = Date.now();
  };

  while (!signal.aborted) {
    try {
      if (Date.now() - lastBeat >= HEARTBEAT_MS) { await beat(); emit({ kind: "online" }); }
      const out = await call<{ jobs: HubJob[] }>(f, `${api}/jobs?wait=${POLL_WAIT_S}`, { token, signal, timeoutMs: (POLL_WAIT_S + 10) * 1000 });
      let allReported = true;
      for (const job of out?.jobs ?? []) {
        if (signal.aborted) break;
        const result = await printOne(job, d.transport, seen);
        try {
          await call(f, `${api}/jobs/${job.id}/result`, { method: "POST", token, signal, body: result.ok ? { ok: true } : { ok: false, error: result.error } });
          emit(result.ok ? { kind: "printed", id: job.id } : { kind: "failed", id: job.id, error: result.error });
        } catch (e) {
          if (e instanceof HubHttpError && e.status === 401) throw e;
          allReported = false;                      // the slip is printed (and remembered in `seen`); the server will ask again and get "ok"
          emit({ kind: "error", error: e instanceof Error ? e.message : String(e) });
        }
        if (!result.ok && result.fatal) { emit({ kind: "stopped", reason: result.error }); return; }   // a half-written slip must not be repeated blindly
      }
      if (allReported) backoff = 1000;
      else { await sleep(backoff, signal); backoff = Math.min(backoff * 2, 30_000); }   // a failing result POST must not spin
    } catch (e) {
      if (signal.aborted) break;
      const status = e instanceof HubHttpError ? e.status : 0;
      emit({ kind: "error", error: e instanceof Error ? e.message : String(e) });
      if (status === 401) { emit({ kind: "stopped", reason: "unpaired" }); return; } // hub revoked or token invalid: stop, the page asks to pair again
      await sleep(backoff, signal);
      backoff = Math.min(backoff * 2, 30_000);
    }
  }
}

async function printOne(job: HubJob, t: UsbTransport, seen: SeenJobs): Promise<{ ok: true } | { ok: false; error: string; fatal?: boolean }> {
  if (job.printer.connection !== "system") return { ok: false, error: "This phone prints only to its USB printer; this slip is for a network printer." };
  if (seen.has(job.id)) return { ok: true }; // already sent to the printer: do not print it twice
  let bytes: Uint8Array;
  try { bytes = b64ToBytes(job.payload_b64); } catch (e) { return { ok: false, error: e instanceof Error ? e.message : "bad payload" }; }
  try { await t.write(bytes); } catch (e) { return { ok: false, fatal: true, error: `USB printer: ${e instanceof Error ? e.message : String(e)}` }; }   // unplugged, stalled or cut off mid-slip
  seen.add(job.id);
  return { ok: true };
}
