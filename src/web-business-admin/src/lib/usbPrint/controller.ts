/**
 * The phone's print hub as ONE long-lived object, outside any page: leaving More > USB printer (to take an order, open another tab) must not
 * stop printing. The page only shows its state and presses its buttons. Pairing and printed-job ids live in localStorage (store.ts).
 */
import { useSyncExternalStore } from "react";
import { API_BASE, api } from "@/lib/api";
import { pairHub, runUsbHub, type HubConfig, type HubEvent, type UsbTransport } from "./core";
import { clearHub, loadAutostart, loadHub, persistedSeen, saveAutostart, saveHub } from "./store";
import { knownUsbPrinter, onUsbDisconnect, pickUsbPrinter, webUsbSupported } from "./webusb";

export interface UsbHubState { supported: boolean; cfg: HubConfig | null; printer: UsbTransport | null; running: boolean; msg: string | null; log: string[] }

const enc = new TextEncoder();
/** A tiny ESC/POS test slip (init, centred title, 32-column ruler, feed, cut). */
export const testSlip = (name: string) => Uint8Array.from([0x1b, 0x40, 0x1b, 0x61, 1, ...enc.encode(`PRINTER TEST\n${name}\n`), 0x1b, 0x61, 0,
  ...enc.encode("12345678901234567890123456789012\n--------------------------------\nIf this slip is readable, the\nphone can print KOTs and bills.\n\n\n"), 0x1d, 0x56, 0x41, 3]);

let state: UsbHubState = { supported: true, cfg: null, printer: null, running: false, msg: null, log: [] };
let booted = false;
let stop: AbortController | null = null;
let wake: { release(): Promise<void> } | null = null;
const listeners = new Set<() => void>();
const set = (patch: Partial<UsbHubState>) => { state = { ...state, ...patch }; listeners.forEach((l) => l()); };
const note = (s: string) => set({ log: [`${new Date().toLocaleTimeString("en-IN")} ${s}`, ...state.log].slice(0, 8) });
const fail = (e: unknown) => set({ msg: e instanceof Error ? e.message : "Something went wrong." });

type WakeNav = { wakeLock?: { request(t: "screen"): Promise<{ release(): Promise<void> }> } };
async function keepAwake() {
  try { wake = (await (navigator as unknown as WakeNav).wakeLock?.request("screen")) ?? null; } catch { wake = null; /* the screen may sleep */ }
}

function boot() {
  if (booted || typeof window === "undefined") return;
  booted = true;
  set({ supported: webUsbSupported(), cfg: loadHub() });
  // A paired phone whose printer is still plugged in (Chrome remembers the permission) resumes printing by itself: no page to open, no button to press.
  void knownUsbPrinter().then((p) => { if (p) { set({ printer: p }); if (state.cfg && loadAutostart()) void usbHub.start(); } }).catch(() => undefined);
  onUsbDisconnect(() => { if (state.printer) { halt(); set({ printer: null, msg: "The USB printer was unplugged. Plug it in and choose it again." }); } });
  // Chrome drops the wake lock when the tab is hidden: ask again when it is visible while printing
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && state.running) void keepAwake(); });
}

export function halt() { stop?.abort(); }
/** Wakes the hub up (loads the pairing, finds the plugged-in printer, resumes printing): called once when the app opens, on every screen. */
/** Called when the app opens: only a device whose printing was ON last time takes hold of the printer (the interface can be held by one app / tab only, so a device that never printed must leave it free). */
export const bootUsbHub = () => { if (loadHub() && loadAutostart()) boot(); };

export const usbHub = {
  async pair(code: string) {
    set({ msg: null });
    try { const c = await pairHub(fetch, API_BASE, code); saveHub(c); set({ cfg: c, msg: "Paired with the restaurant." }); } catch (e) { fail(e); }
  },
  /** The signed-in owner / manager makes THIS device the print hub: the pairing code is created and used here, nobody types anything. */
  async pairHere() {
    set({ msg: null });
    try {
      const p = await api.newHubPairing();
      const c = await pairHub(fetch, API_BASE, p.code, "Counter device (USB)", "web");
      saveHub(c); set({ cfg: c, msg: "This device is now the print hub. Choose the USB printer next." });
    } catch (e) { fail(e); }
  },
  unpair() { saveAutostart(false); halt(); clearHub(); set({ cfg: null }); },
  async choose() { set({ msg: null }); try { set({ printer: await pickUsbPrinter() }); } catch (e) { fail(e); } },
  async test() {
    set({ msg: null });
    if (!state.printer) return;
    try { await state.printer.write(testSlip(state.printer.name)); set({ msg: "Test slip sent." }); } catch (e) { fail(e); }
  },
  async start() {
    const { cfg, printer, running } = state;
    if (!cfg || !printer || running) return;
    const ac = new AbortController(); stop = ac;
    saveAutostart(true);
    set({ msg: null, running: true });
    await keepAwake();
    const onEvent = (e: HubEvent) => {
      if (e.kind === "printed") note("Printed a slip");
      else if (e.kind === "failed") note(`Could not print: ${e.error}`);
      else if (e.kind === "error") note(e.error);
      else if (e.kind === "stopped") {
        if (e.reason === "unpaired") { saveAutostart(false); clearHub(); set({ cfg: null, msg: "This phone is no longer paired (the hub was removed). Pair it again." }); }
        else set({ msg: `Printing stopped: ${e.reason}. Check the printer, then press Start printing.` });
      }
    };
    await runUsbHub({ cfg, transport: printer, onEvent, seen: persistedSeen() }, ac.signal);
    void wake?.release(); wake = null;
    set({ running: false });
  },
  stop() { saveAutostart(false); halt(); }, // the user's own Stop: do not start again by itself
};

const subscribe = (cb: () => void) => { boot(); listeners.add(cb); return () => { listeners.delete(cb); }; };
const server: UsbHubState = { supported: true, cfg: null, printer: null, running: false, msg: null, log: [] };
export const useUsbHub = (): UsbHubState => useSyncExternalStore(subscribe, () => state, () => server);
