"use client";
import { useEffect, useRef, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { API_BASE } from "@/lib/api";
import { pairHub, runUsbHub, type HubConfig, type HubEvent, type UsbTransport } from "@/lib/usbPrint/core";
import { clearHub, loadHub, saveHub } from "@/lib/usbPrint/store";
import { knownUsbPrinter, pickUsbPrinter, webUsbSupported } from "@/lib/usbPrint/webusb";

const enc = new TextEncoder();
/** A tiny ESC/POS test slip (init, centred title, 32-column ruler, feed, cut). */
const testSlip = (name: string) => Uint8Array.from([0x1b, 0x40, 0x1b, 0x61, 1, ...enc.encode(`PRINTER TEST\n${name}\n`), 0x1b, 0x61, 0,
  ...enc.encode("12345678901234567890123456789012\n--------------------------------\nIf this slip is readable, the\nphone can print KOTs and bills.\n\n\n"), 0x1d, 0x56, 0x41, 3]);

/** More > USB printer: this phone acts as the print hub for a USB printer plugged into it (WebUSB). */
export default function UsbPrinter() {
  const [supported, setSupported] = useState(true);
  const [cfg, setCfg] = useState<HubConfig | null>(null);
  const [code, setCode] = useState("");
  const [printer, setPrinter] = useState<UsbTransport | null>(null);
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const stop = useRef<AbortController | null>(null);
  const wake = useRef<{ release(): Promise<void> } | null>(null);

  useEffect(() => {
    void Promise.resolve().then(() => { setSupported(webUsbSupported()); setCfg(loadHub()); }); // browser-only state, read after mount
    void knownUsbPrinter().then(setPrinter).catch(() => undefined);
    return () => { stop.current?.abort(); void wake.current?.release(); };
  }, []);

  const note = (s: string) => setLog((l) => [`${new Date().toLocaleTimeString("en-IN")} ${s}`, ...l].slice(0, 8));
  const fail = (e: unknown) => setMsg(e instanceof Error ? e.message : "Something went wrong.");

  async function pair() {
    setMsg(null);
    try { const c = await pairHub(fetch, API_BASE, code); saveHub(c); setCfg(c); setCode(""); setMsg("Paired with the restaurant."); } catch (e) { fail(e); }
  }
  async function choose() { setMsg(null); try { setPrinter(await pickUsbPrinter()); } catch (e) { fail(e); } }
  async function test() { setMsg(null); if (!printer) return; try { await printer.write(testSlip(printer.name)); setMsg("Test slip sent."); } catch (e) { fail(e); } }

  async function start() {
    if (!cfg || !printer || running) return;
    setMsg(null); setRunning(true);
    const ac = new AbortController(); stop.current = ac;
    try { wake.current = await (navigator as unknown as { wakeLock?: { request(t: "screen"): Promise<{ release(): Promise<void> }> } }).wakeLock?.request("screen") ?? null; } catch { /* screen may sleep */ }
    const onEvent = (e: HubEvent) => {
      if (e.kind === "printed") note("Printed a slip");
      else if (e.kind === "failed") note(`Could not print: ${e.error}`);
      else if (e.kind === "error") note(e.error);
    };
    await runUsbHub({ cfg, transport: printer, onEvent }, ac.signal);
    setRunning(false); void wake.current?.release(); wake.current = null;
    if (!ac.signal.aborted) { setMsg("This phone is no longer paired (the hub was removed). Pair it again."); clearHub(); setCfg(null); }
  }
  const halt = () => { stop.current?.abort(); };

  return (
    <AppShell title="USB printer">
      {!supported && <div className="card"><p>This browser cannot use USB printers. Open the app in Chrome on Android (https) with the printer plugged in.</p></div>}
      <div className="card">
        <h2 className="sec">1. Pair this phone</h2>
        {cfg ? <p className="small muted">Paired. <button className="btn outline" onClick={() => { halt(); clearHub(); setCfg(null); }}>Unpair</button></p> : (
          <>
            <p className="small muted">In the business app open Manage, Printers, Add print hub and type the code here. It is needed only once.</p>
            <label className="field"><span>Pairing code</span><input value={code} onChange={(e) => setCode(e.target.value)} autoCapitalize="characters" autoComplete="off" /></label>
            <button className="btn primary grad block" disabled={code.trim().length < 10} onClick={() => void pair()}>Pair</button>
          </>
        )}
      </div>
      <div className="card">
        <h2 className="sec">2. USB printer</h2>
        <p className="small muted">{printer ? `Connected: ${printer.name}` : "Plug the printer into this phone with a USB-C cable, then choose it."}</p>
        <button className="btn outline block" disabled={!supported} onClick={() => void choose()}>{printer ? "Choose another printer" : "Choose USB printer"}</button>
        {printer && <button className="btn outline block" style={{ marginTop: 8 }} onClick={() => void test()}>Print test slip</button>}
      </div>
      <div className="card">
        <h2 className="sec">3. Print KOTs and bills</h2>
        <p className="small muted">Keep this screen open while the restaurant is working. Slips from every phone and the counter print here. Use one print hub per outlet: switch off the PC hub first.</p>
        {running ? <button className="btn outline block" onClick={halt}>Stop printing</button>
          : <button className="btn primary grad block" disabled={!cfg || !printer} onClick={() => void start()}>Start printing</button>}
        {running && <p className="small" role="status">Printing is on.</p>}
        {log.length > 0 && <ul className="small muted">{log.map((l) => <li key={l}>{l}</li>)}</ul>}
      </div>
      {msg && <p className="small" role="status">{msg}</p>}
    </AppShell>
  );
}
