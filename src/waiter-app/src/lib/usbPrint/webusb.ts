/** WebUSB transport for a USB printer (USB class 7) plugged into this phone. Chrome on Android, HTTPS, one tap to allow the device. */
import type { UsbTransport } from "./core";

/* Minimal WebUSB typings (the DOM lib of this project does not ship them). */
interface UsbEndpoint { endpointNumber: number; direction: "in" | "out" }
interface UsbAlt { alternateSetting: number; interfaceClass: number; endpoints: UsbEndpoint[] }
interface UsbInterface { interfaceNumber: number; claimed: boolean; alternates: UsbAlt[] }
interface UsbDevice {
  productName?: string; manufacturerName?: string; opened: boolean;
  configuration: { interfaces: UsbInterface[] } | null;
  open(): Promise<void>; close(): Promise<void>; selectConfiguration(n: number): Promise<void>;
  claimInterface(n: number): Promise<void>; selectAlternateInterface(n: number, alt: number): Promise<void>;
  transferOut(ep: number, data: BufferSource): Promise<{ status: string; bytesWritten: number }>;
}
interface UsbApi { requestDevice(o: { filters: { classCode: number }[] }): Promise<UsbDevice>; getDevices(): Promise<UsbDevice[]> }

const usb = (): UsbApi | null => (typeof navigator !== "undefined" && "usb" in navigator ? (navigator as unknown as { usb: UsbApi }).usb : null);
export const webUsbSupported = (): boolean => usb() !== null && (typeof window === "undefined" || window.isSecureContext);

const CHUNK = 4096;

async function open(d: UsbDevice): Promise<UsbTransport> {
  if (!d.opened) await d.open();
  if (!d.configuration) await d.selectConfiguration(1);
  const iface = d.configuration?.interfaces.find((i) => i.alternates.some((a) => a.interfaceClass === 7 && a.endpoints.some((e) => e.direction === "out")));
  if (!iface) throw new Error("This USB device has no printer interface");
  const alt = iface.alternates.find((a) => a.interfaceClass === 7 && a.endpoints.some((e) => e.direction === "out"))!;
  const ep = alt.endpoints.find((e) => e.direction === "out")!.endpointNumber;
  if (!iface.claimed) await d.claimInterface(iface.interfaceNumber);
  if (alt.alternateSetting !== 0) await d.selectAlternateInterface(iface.interfaceNumber, alt.alternateSetting);
  const name = [d.manufacturerName, d.productName].filter(Boolean).join(" ").trim() || "USB printer";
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
