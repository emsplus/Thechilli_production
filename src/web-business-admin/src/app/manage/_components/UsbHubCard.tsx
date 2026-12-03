"use client";

import { Badge, Button, Notice } from "@chilli/ui";
import { Card, CardHeader, toast, useConfirm } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { usbHub, useUsbHub } from "@/lib/usbPrint/controller";
import { useManage } from "./manage-context";

/**
 * Print from the tablet / phone / laptop in front of you, with the printer plugged in by USB: no program to install, no code to type.
 * This device becomes the print hub (it pairs itself with the signed-in owner / manager), you choose the printer once, and from then
 * on it prints whenever this app is open. Chrome on Android (or ChromeOS / Linux / Mac) with a USB printer; Windows keeps its own printer driver.
 */
export function UsbHubCard({ reload }: { reload: () => Promise<void> }) {
  const { supported, cfg, printer, running, msg, log } = useUsbHub();
  const { me } = useManage();
  const confirm = useConfirm();
  const canManage = me.permissions ? me.permissions.includes("printing.manage") : true;
  if (!canManage) return null;
  async function clearQueue() {
    if (!(await confirm({ title: "Clear the print queue?", description: "Every slip still waiting will NOT be printed (use this when old slips are stuck). Printed slips are not touched.", confirmLabel: "Clear queue", tone: "danger" }))) return;
    try { const r = await api.clearPrintQueue(); toast.success(`Cleared ${r.cleared} slip${r.cleared === 1 ? "" : "s"} from the queue`); await reload(); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Could not clear the queue"); }
  }
  const status = running ? <Badge tone="success">Printing is on</Badge> : cfg && printer ? <Badge tone="warning">Ready, not printing</Badge> : <Badge tone="neutral">Not set up</Badge>;
  return (
    <Card data-testid="usb-hub-card">
      <CardHeader title="Print from this device (USB)" description="Plug the printer into this tablet / phone with a USB cable and print from it. Keep this app open and the device charging." action={status} />
      {!supported && <Notice tone="warning" className="mb-3">This browser cannot use a USB printer. Open this page in Chrome on Android (https) with the printer plugged in.</Notice>}
      {msg && <Notice tone="info" className="mb-3">{msg}</Notice>}
      <ol className="space-y-3 text-sm">
        <li className="flex flex-wrap items-center gap-3"><span className="font-semibold text-fg">1.</span>
          {cfg ? <><span className="text-fg-muted">This device is the print hub.</span><Button size="sm" variant="secondary" onClick={() => usbHub.unpair()}>Stop using this device</Button></>
            : <Button data-testid="usb-use-device" variant="primary" disabled={!supported} onClick={() => void usbHub.pairHere().then(() => reload())}>Use this device as the print hub</Button>}
        </li>
        <li className="flex flex-wrap items-center gap-3"><span className="font-semibold text-fg">2.</span>
          <span className="text-fg-muted">{printer ? `Connected: ${printer.name}` : "USB printer: plug it in, then choose it."}</span>
          <Button size="sm" variant="secondary" disabled={!supported || !cfg} onClick={() => void usbHub.choose()}>{printer ? "Choose another printer" : "Choose USB printer"}</Button>
          {printer && <Button size="sm" variant="secondary" onClick={() => void usbHub.test()}>Print test slip</Button>}
        </li>
        <li className="flex flex-wrap items-center gap-3"><span className="font-semibold text-fg">3.</span>
          {running ? <Button size="sm" variant="secondary" onClick={() => usbHub.stop()}>Stop printing</Button>
            : <Button size="sm" variant="primary" disabled={!cfg || !printer} onClick={() => void usbHub.start().then(() => reload())}>Start printing</Button>}
          <span className="text-fg-muted">After this it starts by itself whenever the app is open.</span>
        </li>
        <li className="flex flex-wrap items-center gap-3"><span className="font-semibold text-fg">&bull;</span>
          <Button data-testid="usb-clear-queue" size="sm" variant="secondary" onClick={() => void clearQueue()}>Clear stuck slips (print queue)</Button>
          <span className="text-fg-muted">If old slips are stuck, clear them; new ones then print normally.</span>
        </li>
      </ol>
      {log.length > 0 && <ul className="mt-3 space-y-0.5 text-xs text-fg-muted">{log.map((l, i) => <li key={`${i}-${l}`}>{l}</li>)}</ul>}
    </Card>
  );
}
