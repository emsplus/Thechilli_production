import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanName, describeUsb, pickUsbPrinter } from "./webusb";

type Ep = { endpointNumber: number; direction: "in" | "out" };
const iface = (n: number, cls: number, eps: Ep[]) => ({ interfaceNumber: n, claimed: false, alternates: [{ alternateSetting: 0, interfaceClass: cls, endpoints: eps }] });
const OUT1: Ep = { endpointNumber: 1, direction: "out" }, IN2: Ep = { endpointNumber: 2, direction: "in" }, OUT3: Ep = { endpointNumber: 3, direction: "out" };

function fake(opts: { claimFails: number[]; resetWorks?: boolean }) {
  const written: number[] = []; const claims: number[] = [];
  const d = {
    productName: "H58 Printer", manufacturerName: "Thermal", vendorId: 0x0416, productId: 0x5011, opened: false,
    configuration: { interfaces: [iface(0, 7, [OUT1, IN2]), iface(1, 255, [OUT3])] }, configurations: [{ configurationValue: 1 }],
    open: async () => { d.opened = true; }, close: async () => { d.opened = false; }, selectConfiguration: async () => undefined,
    reset: async () => { if (!opts.resetWorks) throw new Error("reset failed"); },
    claimInterface: async (n: number) => { claims.push(n); if (opts.claimFails.includes(n) && !(opts.resetWorks && claims.filter((x) => x === n).length > 1)) throw new Error("Unable to claim interface."); },
    selectAlternateInterface: async () => undefined,
    transferOut: async (ep: number, data: BufferSource) => { written.push(ep); return { status: "ok", bytesWritten: (data as Uint8Array).length }; },
  };
  vi.stubGlobal("navigator", { usb: { requestDevice: async () => d, getDevices: async () => [d] } });
  return { d, written, claims };
}
afterEach(() => { vi.unstubAllGlobals(); });

describe("USB printer transport", () => {
  it("describes the device: ids and every interface with its class and endpoints", () => {
    const { d } = fake({ claimFails: [] });
    expect(describeUsb(d as never)).toBe("0416:5011 #0[c7/a0/out1in1] #1[c255/a0/out1in0]");
  });
  it("claims the printer-class interface and writes to its OUT endpoint", async () => {
    const f = fake({ claimFails: [] });
    const t = await pickUsbPrinter(); expect(t.name).toBe("Thermal H58 Printer");
    await t.write(Uint8Array.from([1, 2, 3])); expect(f.claims).toEqual([0]); expect(f.written).toEqual([1]);
  });
  it("when the printer-class interface cannot be claimed, the next interface with an OUT endpoint is used", async () => {
    const f = fake({ claimFails: [0] });
    const t = await pickUsbPrinter(); await t.write(Uint8Array.from([9]));
    expect(f.written).toEqual([3]); // the OUT endpoint of interface 1
  });
  it("a claim that works after a reset is accepted", async () => {
    const f = fake({ claimFails: [0], resetWorks: true });
    const t = await pickUsbPrinter(); await t.write(Uint8Array.from([9]));
    expect(f.written).toEqual([1]);
  });
  it("when nothing can be claimed the error says what the device offers and what failed", async () => {
    fake({ claimFails: [0, 1] });
    await expect(pickUsbPrinter()).rejects.toThrow(/0416:5011 #0\[c7\/a0\/out1in1\] #1\[c255\/a0\/out1in0\].*interface 0: claim: Unable to claim interface.*interface 1/);
  });
});

describe("USB names padded with NUL bytes (Brew & Bite, 2026-12-04)", () => {
  it("cleanName turns NULs and control characters into single spaces", () => {
    expect(cleanName("USB Print\u0000\u0000\u0000\u0000 USB Printer Port\u0000\u0000")).toBe("USB Print USB Printer Port");
    expect(cleanName("  A\tB\r\nC  ")).toBe("A B C");
    expect(cleanName(undefined)).toBe("");
  });
  it("the transport name carries no control character", async () => {
    const f = fake({ claimFails: [] });
    (f.d as { productName: string }).productName = "USB Print\u0000\u0000\u0000 USB Printer Port\u0000\u0000";
    (f.d as { manufacturerName: string }).manufacturerName = "\u0000\u0000";
    const t = await pickUsbPrinter();
    expect(t.name).toBe("USB Print USB Printer Port");
  });
});
