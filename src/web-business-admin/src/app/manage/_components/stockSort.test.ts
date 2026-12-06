import { describe, expect, it } from "vitest";
import { sortByStockAge } from "./InventoryTab";

const it_ = (id: string, at?: string) => ({ id, last_received: at ? { at } : null });
const ids = (xs: { id: string }[]) => xs.map((x) => x.id).join("");

describe("sortByStockAge", () => {
  const list = [it_("a", "2026-11-10T10:00:00Z"), it_("b"), it_("c", "2026-12-01T10:00:00Z"), it_("d", "2026-10-01T10:00:00Z")];
  it("default keeps the order", () => expect(ids(sortByStockAge(list, "default"))).toBe("abcd"));
  it("new stock: latest delivery first, never-delivered last", () => expect(ids(sortByStockAge(list, "new"))).toBe("cadb"));
  it("old stock: longest ago first, never-delivered last", () => expect(ids(sortByStockAge(list, "old"))).toBe("dacb"));
  it("does not mutate the input", () => { sortByStockAge(list, "new"); expect(ids(list)).toBe("abcd"); });
  it("is stable for equal dates", () => expect(ids(sortByStockAge([it_("x", "2026-12-01"), it_("y", "2026-12-01")], "new"))).toBe("xy"));
});
