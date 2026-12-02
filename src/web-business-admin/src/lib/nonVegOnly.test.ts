import { describe, expect, test } from "vitest";
import { isNonVegOnlyMatch, isVegOnlyMatch } from "./menuAdmin";
import { blockers, doneHolds, nonVegText, type DoneState } from "../app/pos/_components/voiceSheet";

describe("Non-veg only at the counter", () => {
  test("non-veg and egg dishes match; veg and unmarked dishes do not", () => {
    expect(isNonVegOnlyMatch({ food_type: "non_veg" })).toBe(true);
    expect(isNonVegOnlyMatch({ food_type: "egg" })).toBe(true);
    expect(isNonVegOnlyMatch({ is_veg: false })).toBe(true);
    expect(isNonVegOnlyMatch({ food_type: "veg" })).toBe(false);
    expect(isNonVegOnlyMatch({})).toBe(false);
  });
  test("the two filters never match the same dish", () => {
    for (const f of [{ food_type: "veg" }, { food_type: "non_veg" }, { food_type: "egg" }, {}]) expect(isVegOnlyMatch(f) && isNonVegOnlyMatch(f)).toBe(false);
  });
  test("voice: a dish the filter hides is held with a message that names Non-veg only", () => {
    const names: Record<string, string> = { mp: "Matar Paneer" };
    const nameOf = (id: string) => names[id] ?? id;
    expect(blockers([{ heard: "mp", itemId: "mp", veto: "nonveg" }], nameOf, () => false)).toEqual([nonVegText("Matar Paneer")]);
    const s: DoneState = { lines: [{ heard: "mp", itemId: "mp", qty: 1, issues: [], veto: "nonveg" }], unmatched: [], tableAmbiguous: null, busyTable: null, command: null, billOk: true, hasOther: false };
    expect(doneHolds(s, nameOf, () => false)[0].say).toMatch(/Matar Paneer.*Non-veg only is on/);
  });
});
