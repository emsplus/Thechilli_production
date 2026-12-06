import { describe, expect, it } from "vitest";
import { priceOf } from "./promptDraft";

describe("priceOf", () => {
  it("accepts numbers and a decimal comma", () => { expect(priceOf("20")).toBe("20.00"); expect(priceOf("22,5")).toBe("22.50"); expect(priceOf(" 0 ")).toBe("0.00"); });
  it("refuses empty, negative and junk", () => { expect(priceOf("")).toBeNull(); expect(priceOf("-3")).toBeNull(); expect(priceOf("abc")).toBeNull(); });
});
