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
