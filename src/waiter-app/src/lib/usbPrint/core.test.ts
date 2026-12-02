import { describe, expect, it, vi } from "vitest";
import { b64ToBytes, normalizeServer, runUsbHub, type HubEvent, type UsbTransport } from "./core";

const b64 = (s: string) => btoa(s);
const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json" } });

describe("helpers", () => {
  it("normalizes the server address", () => {
    expect(normalizeServer("api.x.in/")).toBe("https://api.x.in");
    expect(normalizeServer("https://api.x.in/api/v1")).toBe("https://api.x.in");
  });
  it("decodes base64 strictly", () => {
    expect(Array.from(b64ToBytes(b64("AB")))).toEqual([65, 66]);
    expect(() => b64ToBytes("not base64!")).toThrow();
    expect(() => b64ToBytes("")).toThrow();
  });
});

describe("runUsbHub", () => {
  const cfg = { server: "https://api.x.in", token: "tok", hubId: "h1" };
  const sleep = async () => undefined;

  function setup(jobsReplies: Response[]) {
    const writes: Uint8Array[] = [];
    const transport: UsbTransport = { name: "USB printer", write: async (b) => { writes.push(b); } };
    const results: unknown[] = [];
    const ac = new AbortController();
    let polls = 0;
    const fetchImpl = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/heartbeat")) return json({ printers: [] });
      if (url.includes("/jobs?")) { const r = jobsReplies[polls++]; if (!r) { ac.abort(); return json({ jobs: [] }); } return r; }
      if (url.includes("/result")) { results.push(JSON.parse(String(init?.body))); return new Response(null, { status: 204 }); }
      throw new Error(`unexpected ${url}`);
    }) as unknown as typeof fetch;
    const events: HubEvent[] = [];
    return { run: () => runUsbHub({ cfg, transport, fetchImpl, sleep, onEvent: (e) => events.push(e) }, ac.signal), writes, results, events };
  }

  it("prints a system job and reports ok", async () => {
    const t = setup([json({ jobs: [{ id: "j1", attempts: 0, printer: { connection: "system", system_name: "x" }, payload_b64: b64("HELLO") }] })]);
    await t.run();
    expect(t.writes.map((w) => String.fromCharCode(...w))).toEqual(["HELLO"]);
    expect(t.results).toEqual([{ ok: true }]);
  });

  it("fails a LAN job with a clear message and prints nothing", async () => {
    const t = setup([json({ jobs: [{ id: "j2", attempts: 0, printer: { connection: "lan", system_name: null }, payload_b64: b64("X") }] })]);
    await t.run();
    expect(t.writes).toHaveLength(0);
    expect(t.results[0]).toMatchObject({ ok: false });
  });

  it("does not print a requeued job twice", async () => {
    const job = { id: "j3", attempts: 1, printer: { connection: "system", system_name: "x" }, payload_b64: b64("A") };
    const t = setup([json({ jobs: [job] }), json({ jobs: [job] })]);
    await t.run();
    expect(t.writes).toHaveLength(1);
    expect(t.results).toEqual([{ ok: true }, { ok: true }]);
  });

  it("stops when the hub token is rejected (401)", async () => {
    const t = setup([new Response("no", { status: 401 })]);
    await t.run();
    expect(t.events.some((e) => e.kind === "error")).toBe(true);
    expect(t.writes).toHaveLength(0);
  });
});

describe("hub loop safety", () => {
  const cfg = { server: "https://api.x.in", token: "tok", hubId: "h1" };
  const sleepSpy = () => { const calls: number[] = []; return { calls, sleep: async (ms: number) => { calls.push(ms); } }; };
  const job = (id: string, payload = "A") => ({ id, attempts: 0, printer: { connection: "system", system_name: "x" }, payload_b64: btoa(payload) });

  function run(replies: Response[], transport: UsbTransport, extra: Partial<Parameters<typeof runUsbHub>[0]> = {}, resultStatus = 204) {
    const ac = new AbortController(); let polls = 0; const urls: string[] = [];
    const fetchImpl = vi.fn(async (url: string) => {
      urls.push(url);
      if (url.endsWith("/heartbeat")) return json({ printers: [] });
      if (url.includes("/jobs?")) { const r = replies[polls++]; if (!r) { ac.abort(); return json({ jobs: [] }); } return r; }
      return new Response(null, { status: resultStatus });
    }) as unknown as typeof fetch;
    const events: HubEvent[] = [];
    return { go: () => runUsbHub({ cfg, transport, fetchImpl, onEvent: (e) => events.push(e), ...extra }, ac.signal), events, urls };
  }

  it("polls for 15 s and beats every 15 s, inside the server's 45 s offline limit", async () => {
    const t: UsbTransport = { name: "P", write: async () => undefined };
    const r = run([json({ jobs: [] })], t, { sleep: async () => undefined });
    await r.go();
    expect(r.urls.find((u) => u.includes("/jobs?"))).toMatch(/wait=15$/);
  });

  it("a printer that fails to write stops the hub (no blind repeats of a half-written slip) and reports the job as failed", async () => {
    const t: UsbTransport = { name: "P", write: async () => { throw new Error("transfer stall"); } };
    const r = run([json({ jobs: [job("j1"), job("j2")] }), json({ jobs: [job("j3")] })], t, { sleep: async () => undefined });
    await r.go();
    expect(r.events.filter((e) => e.kind === "failed")).toHaveLength(1);       // j2 and j3 are left to the server
    expect(r.events.at(-1)).toEqual({ kind: "stopped", reason: expect.stringContaining("transfer stall") });
  });

  it("an unpaired hub (401) reports stopped/unpaired", async () => {
    const t: UsbTransport = { name: "P", write: async () => undefined };
    const r = run([new Response("no", { status: 401 })], t);
    await r.go();
    expect(r.events.at(-1)).toEqual({ kind: "stopped", reason: "unpaired" });
  });

  it("when the result cannot be posted the slip is still remembered and the loop backs off instead of spinning", async () => {
    const written: string[] = [];
    const t: UsbTransport = { name: "P", write: async (b) => { written.push(String.fromCharCode(...b)); } };
    const seen = new Set<string>(); const sp = sleepSpy();
    const same = job("j9", "Z");
    const r = run([json({ jobs: [same] }), json({ jobs: [same] }), json({ jobs: [same] })], t, { seen, sleep: sp.sleep }, 500);
    await r.go();
    expect(written).toEqual(["Z"]);                                            // printed once although the server kept asking
    expect(seen.has("j9")).toBe(true);
    expect(sp.calls.length).toBeGreaterThanOrEqual(2);
    expect(sp.calls[1]).toBeGreaterThan(sp.calls[0]);                          // the wait grows (1 s, 2 s, ...)
  });

  it("a job already in the persisted set is not printed again after a reload", async () => {
    const written: string[] = []; const t: UsbTransport = { name: "P", write: async (b) => { written.push(String.fromCharCode(...b)); } };
    const r = run([json({ jobs: [job("old")] })], t, { seen: new Set(["old"]), sleep: async () => undefined });
    await r.go();
    expect(written).toEqual([]);
  });
});

describe("persistedSeen", () => {
  it("survives a new instance (a reload) and keeps only the newest ids", async () => {
    const mem = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v), removeItem: (k: string) => void mem.delete(k) });
    const { persistedSeen } = await import("./store");
    const a = persistedSeen();
    for (let i = 0; i < 305; i++) a.add(`job-${i}`);
    const b = persistedSeen();                                                 // as after a page reload
    expect(b.has("job-304")).toBe(true);
    expect(b.has("job-0")).toBe(false);                                        // older than the newest 300
    vi.unstubAllGlobals();
  });
});
