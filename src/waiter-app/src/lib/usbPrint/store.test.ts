import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { loadAutostart, saveAutostart } from "./store";

const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) }; };
beforeEach(() => { vi.stubGlobal("localStorage", mem()); });
afterEach(() => { vi.unstubAllGlobals(); });

describe("printing resumes by itself", () => {
  it("is off until printing was started", () => expect(loadAutostart()).toBe(false));
  it("Start printing turns it on, the user's Stop (or Unpair) turns it off", () => {
    saveAutostart(true); expect(loadAutostart()).toBe(true);
    saveAutostart(false); expect(loadAutostart()).toBe(false);
  });
  it("storage that throws never breaks the app", () => {
    vi.stubGlobal("localStorage", { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); }, removeItem: () => { throw new Error("blocked"); } });
    expect(loadAutostart()).toBe(false);
    expect(() => saveAutostart(true)).not.toThrow();
  });
});
