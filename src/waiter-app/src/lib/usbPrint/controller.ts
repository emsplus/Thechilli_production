/**
 * The phone's print hub as ONE long-lived object, outside any page: leaving More > USB printer (to take an order, open another tab) must not
 * stop printing. The page only shows its state and presses its buttons. Pairing and printed-job ids live in localStorage (store.ts).
 */
import { useSyncExternalStore } from "react";
import { API_BASE } from "@/lib/api";
import { pairHub, runUsbHub, type HubConfig, type HubEvent, type UsbTransport } from "./core";
import { clearHub, loadHub, persistedSeen, saveHub } from "./store";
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
  void knownUsbPrinter().then((p) => { if (p) set({ printer: p }); }).catch(() => undefined);
  onUsbDisconnect(() => { if (state.printer) { halt(); set({ printer: null, msg: "The USB printer was unplugged. Plug it in and choose it again." }); } });
  // Chrome drops the wake lock when the tab is hidden: ask again when it is visible while printing
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && state.running) void keepAwake(); });
}

export function halt() { stop?.abort(); }

export const usbHub = {
  async pair(code: string) {
    set({ msg: null });
    try { const c = await pairHub(fetch, API_BASE, code); saveHub(c); set({ cfg: c, msg: "Paired with the restaurant." }); } catch (e) { fail(e); }
  },
  unpair() { halt(); clearHub(); set({ cfg: null }); },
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
    set({ msg: null, running: true });
    await keepAwake();
    const onEvent = (e: HubEvent) => {
      if (e.kind === "printed") note("Printed a slip");
      else if (e.kind === "failed") note(`Could not print: ${e.error}`);
      else if (e.kind === "error") note(e.error);
      else if (e.kind === "stopped") {
        if (e.reason === "unpaired") { clearHub(); set({ cfg: null, msg: "This phone is no longer paired (the hub was removed). Pair it again." }); }
        else set({ msg: `Printing stopped: ${e.reason}. Check the printer, then press Start printing.` });
      }
    };
    await runUsbHub({ cfg, transport: printer, onEvent, seen: persistedSeen() }, ac.signal);
    void wake?.release(); wake = null;
    set({ running: false });
  },
  stop() { halt(); },
};

const subscribe = (cb: () => void) => { boot(); listeners.add(cb); return () => { listeners.delete(cb); }; };
const server: UsbHubState = { supported: true, cfg: null, printer: null, running: false, msg: null, log: [] };
export const useUsbHub = (): UsbHubState => useSyncExternalStore(subscribe, () => state, () => server);
