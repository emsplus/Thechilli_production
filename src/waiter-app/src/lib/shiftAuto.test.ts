import { describe, expect, it } from "vitest";
import { NO_AUTO_SHIFT_KEY, autoShiftOutletId, clearShiftEndedOnPurpose, endedShiftOnPurpose, markShiftEndedOnPurpose } from "./shiftAuto";

const base = { outlets: [{ id: "o1" }], hasShift: false, failed: false, endedOnPurpose: false };

describe("auto start of the shift", () => {
  it("one outlet and no shift yet: start it", () => expect(autoShiftOutletId(base)).toBe("o1"));
  it("several outlets: the waiter chooses", () => expect(autoShiftOutletId({ ...base, outlets: [{ id: "o1" }, { id: "o2" }] })).toBeNull());
  it("no outlets, or the list is still loading: nothing to start", () => {
    expect(autoShiftOutletId({ ...base, outlets: [] })).toBeNull();
    expect(autoShiftOutletId({ ...base, outlets: null })).toBeNull();
  });
  it("a shift is already running (the outlet screen is the switcher): leave it", () => expect(autoShiftOutletId({ ...base, hasShift: true })).toBeNull());
  it("the list failed to load: do not guess", () => expect(autoShiftOutletId({ ...base, failed: true })).toBeNull());
  it("the waiter just ended the shift on purpose: wait for a tap", () => expect(autoShiftOutletId({ ...base, endedOnPurpose: true })).toBeNull());
});

describe("the end-of-shift marker", () => {
  const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) }; };
  it("is set when the shift is ended and cleared when a new one is started", () => {
    const s = mem();
    expect(endedShiftOnPurpose(s)).toBe(false);
    markShiftEndedOnPurpose(s); expect(s.getItem(NO_AUTO_SHIFT_KEY)).toBe("1"); expect(endedShiftOnPurpose(s)).toBe(true);
    clearShiftEndedOnPurpose(s); expect(endedShiftOnPurpose(s)).toBe(false);
  });
  it("storage that throws never breaks the page", () => {
    const bad = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); }, removeItem: () => { throw new Error("blocked"); } };
    expect(endedShiftOnPurpose(bad)).toBe(false);
    expect(() => { markShiftEndedOnPurpose(bad); clearShiftEndedOnPurpose(bad); }).not.toThrow();
  });
});
