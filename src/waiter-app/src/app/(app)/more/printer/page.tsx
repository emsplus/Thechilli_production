"use client";
import { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { usbHub, useUsbHub } from "@/lib/usbPrint/controller";

/** More > USB printer: this phone acts as the print hub for a USB printer plugged into it (WebUSB). The hub itself lives in
 *  lib/usbPrint/controller.ts, so it keeps printing when you leave this page. */
export default function UsbPrinter() {
  const { supported, cfg, printer, running, msg, log } = useUsbHub();
  const [code, setCode] = useState("");
  const clean = code.replace(/[\s-]/g, "").toUpperCase();

  return (
    <AppShell title="USB printer">
      {!supported && <div className="card"><p>This browser cannot use USB printers. Open the app in Chrome on Android (https) with the printer plugged in.</p></div>}
      <div className="card">
        <h2 className="sec">1. Pair this phone</h2>
        {cfg ? <p className="small muted">Paired. <button className="btn outline" onClick={() => usbHub.unpair()}>Unpair</button></p> : (
          <>
            <p className="small muted">In the business app open Manage, Printers, Add print hub and type the code here. It is needed only once.</p>
            <label className="field"><span>Pairing code</span><input value={code} onChange={(e) => setCode(e.target.value)} autoCapitalize="characters" autoComplete="off" /></label>
            <button className="btn primary grad block" disabled={clean.length < 10} onClick={() => { void usbHub.pair(clean).then(() => setCode("")); }}>Pair</button>
          </>
        )}
      </div>
      <div className="card">
        <h2 className="sec">2. USB printer</h2>
        <p className="small muted">{printer ? `Connected: ${printer.name}` : "Plug the printer into this phone with a USB-C cable, then choose it."}</p>
        <button className="btn outline block" disabled={!supported} onClick={() => void usbHub.choose()}>{printer ? "Choose another printer" : "Choose USB printer"}</button>
        {printer && <button className="btn outline block" style={{ marginTop: 8 }} onClick={() => void usbHub.test()}>Print test slip</button>}
      </div>
      <div className="card">
        <h2 className="sec">3. Print KOTs and bills</h2>
        <p className="small muted">Slips from every phone and the counter print here. Printing keeps going when you open other screens of this app, but stops if you close the app or the phone sleeps. Use one print hub per outlet: switch off the PC hub first.</p>
        {running ? <button className="btn outline block" onClick={() => usbHub.stop()}>Stop printing</button>
          : <button className="btn primary grad block" disabled={!cfg || !printer} onClick={() => void usbHub.start()}>Start printing</button>}
        {running && <p className="small" role="status">Printing is on.</p>}
        {log.length > 0 && <ul className="small muted">{log.map((l, i) => <li key={`${i}-${l}`}>{l}</li>)}</ul>}
      </div>
      {msg && <p className="small" role="status">{msg}</p>}
    </AppShell>
  );
}
