/** WebUSB transport for a USB printer (USB class 7) plugged into this phone. Chrome on Android, HTTPS, one tap to allow the device. */
import type { UsbTransport } from "./core";

/* Minimal WebUSB typings (the DOM lib of this project does not ship them). */
interface UsbEndpoint { endpointNumber: number; direction: "in" | "out"; type?: string }
interface UsbAlt { alternateSetting: number; interfaceClass: number; endpoints: UsbEndpoint[] }
interface UsbInterface { interfaceNumber: number; claimed: boolean; alternates: UsbAlt[] }
interface UsbConfig { configurationValue: number }
interface UsbDevice {
  productName?: string; manufacturerName?: string; vendorId?: number; productId?: number; opened: boolean;
  configuration: { interfaces: UsbInterface[] } | null; configurations?: UsbConfig[];
  open(): Promise<void>; close(): Promise<void>; selectConfiguration(n: number): Promise<void>;
  claimInterface(n: number): Promise<void>; reset(): Promise<void>; selectAlternateInterface(n: number, alt: number): Promise<void>;
  transferOut(ep: number, data: BufferSource): Promise<{ status: string; bytesWritten: number }>;
}
interface UsbApi { requestDevice(o: { filters: { classCode: number }[] }): Promise<UsbDevice>; getDevices(): Promise<UsbDevice[]> }

const usb = (): UsbApi | null => (typeof navigator !== "undefined" && "usb" in navigator ? (navigator as unknown as { usb: UsbApi }).usb : null);
export const webUsbSupported = (): boolean => usb() !== null && (typeof window === "undefined" || window.isSecureContext);

const CHUNK = 4096;
const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));
/** USB descriptor strings come padded with NUL bytes ("USB Print\0\0\0 USB Printer Port\0\0"): the server refuses a NUL, so control characters become spaces and runs of spaces collapse. */
export const cleanName = (s?: string): string => (s ?? "").replace(/[\u0000-\u001f\u007f-\u009f]+/g, " ").replace(/\s+/g, " ").trim();
const hex = (n?: number) => (n === undefined ? "?" : n.toString(16).padStart(4, "0"));

/** What the device offers, in one line, so a failure can be understood from a photo of the screen: ids, then every interface (class, alt, endpoints). */
export function describeUsb(d: UsbDevice): string {
  const ifs = (d.configuration?.interfaces ?? []).map((i) => `#${i.interfaceNumber}${i.claimed ? "*" : ""}[${i.alternates.map((a) => `c${a.interfaceClass}/a${a.alternateSetting}/out${a.endpoints.filter((e) => e.direction === "out").length}in${a.endpoints.filter((e) => e.direction === "in").length}`).join(" ")}]`);
  return `${hex(d.vendorId)}:${hex(d.productId)} ${ifs.join(" ") || "no interfaces"}`;
}

/** Interfaces that can take print data: the printer class (7) first, then any other interface with an OUT endpoint (some printers hide it under another class). */
function candidates(d: UsbDevice): { iface: UsbInterface; alt: UsbAlt }[] {
  const out: { iface: UsbInterface; alt: UsbAlt; rank: number }[] = [];
  for (const iface of d.configuration?.interfaces ?? []) {
    const alt = iface.alternates.find((a) => a.interfaceClass === 7 && a.endpoints.some((e) => e.direction === "out")) ?? iface.alternates.find((a) => a.endpoints.some((e) => e.direction === "out"));
    if (alt) out.push({ iface, alt, rank: alt.interfaceClass === 7 ? 0 : 1 });
  }
  return out.sort((a, b) => a.rank - b.rank).map(({ iface, alt }) => ({ iface, alt }));
}

/** One app / tab at a time can hold an interface. Try as is; then reset the device; then close and open it again. Says what failed. */
async function claim(d: UsbDevice, n: number): Promise<void> {
  const errs: string[] = [];
  try { await d.claimInterface(n); return; } catch (e) { errs.push(`claim: ${msg(e)}`); }
  try { await d.reset(); if (!d.opened) await d.open(); if (!d.configuration) await d.selectConfiguration(d.configurations?.[0]?.configurationValue ?? 1); await d.claimInterface(n); return; } catch (e) { errs.push(`after reset: ${msg(e)}`); }
  try { try { await d.close(); } catch { /* not open */ } await d.open(); if (!d.configuration) await d.selectConfiguration(d.configurations?.[0]?.configurationValue ?? 1); await d.claimInterface(n); return; } catch (e) { errs.push(`after reopen: ${msg(e)}`); }
  throw new Error(errs.join(" | "));
}

async function open(d: UsbDevice): Promise<UsbTransport> {
  if (!d.opened) await d.open();
  if (!d.configuration) await d.selectConfiguration(d.configurations?.[0]?.configurationValue ?? 1);
  const cands = candidates(d);
  if (cands.length === 0) throw new Error(`This USB device has no interface that takes print data. (${describeUsb(d)})`);
  const failures: string[] = [];
  for (const { iface, alt } of cands) {
    try {
      if (!iface.claimed) await claim(d, iface.interfaceNumber);
      if (alt.alternateSetting !== 0) await d.selectAlternateInterface(iface.interfaceNumber, alt.alternateSetting);
      const ep = alt.endpoints.find((e) => e.direction === "out")!.endpointNumber;
      const name = cleanName([cleanName(d.manufacturerName), cleanName(d.productName)].filter(Boolean).join(" ")) || "USB printer";
      let queue: Promise<unknown> = Promise.resolve();   // one write at a time: a test slip tapped mid-KOT must not interleave its bytes
      const writeNow = async (bytes: Uint8Array) => {
        for (let i = 0; i < bytes.length; i += CHUNK) {
          const r = await d.transferOut(ep, bytes.slice(i, i + CHUNK));
          if (r.status !== "ok") throw new Error(`transfer ${r.status}`);
        }
      };
      return {
        name,
        write(bytes) {
          const run = queue.then(() => writeNow(bytes));
          queue = run.catch(() => undefined);            // a failed write does not block the next one
          return run;
        },
      };
    } catch (e) { failures.push(`interface ${iface.interfaceNumber}: ${msg(e)}`); }
  }
  throw new Error(`The printer cannot be opened: another app or tab may be using it, or Android holds it. Close other apps and tabs, unplug and plug the printer in again, then choose it here. Details: ${describeUsb(d)}. ${failures.join(" ; ")}`);
}

/** Asks the user to pick a printer (must be called from a tap). */
export async function pickUsbPrinter(): Promise<UsbTransport> {
  const u = usb();
  if (!u) throw new Error("This browser cannot talk to USB printers. Use Chrome on Android over https.");
  return open(await u.requestDevice({ filters: [{ classCode: 7 }] }));
}

/** A printer the user already allowed on this phone (no prompt), or null. */
export async function knownUsbPrinter(): Promise<UsbTransport | null> {
  const u = usb();
  if (!u) return null;
  for (const d of await u.getDevices()) { try { return await open(d); } catch { /* try the next one */ } }
  return null;
}

/** Calls `cb` when a USB device is unplugged (the printer): the hub then stops instead of failing every slip. Returns the unsubscribe. */
export function onUsbDisconnect(cb: () => void): () => void {
  const u = usb() as unknown as { addEventListener?: (t: string, f: () => void) => void; removeEventListener?: (t: string, f: () => void) => void } | null;
  u?.addEventListener?.("disconnect", cb);
  return () => u?.removeEventListener?.("disconnect", cb);
}
