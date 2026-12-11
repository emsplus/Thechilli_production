import { describe, expect, it } from "vitest";
import { parsePosDesign } from "./posDesign";

describe("posDesign", () => {
  it("only 'traditional' switches the layout; anything else is modern", () => {
    expect(parsePosDesign("traditional")).toBe("traditional");
    expect(parsePosDesign("modern")).toBe("modern");
    expect(parsePosDesign(null)).toBe("modern");
    expect(parsePosDesign("x")).toBe("modern");
  });
});
