import { describe, expect, it } from "vitest";
import { dishScore, searchByCode, searchDishes } from "./dishSearch";

const menu = ["Paneer Tikka", "Palak Paneer", "Chicken Biryani", "Mutton Biryani", "Masala Chai", "Butter Chicken", "Garlic Naan", "Butter Naan", "Filter Coffee", "Dal Makhani"].map((name) => ({ name }));
const names = (q: string) => searchDishes(menu, q).map((x) => x.name);

describe("dish search (C-15)", () => {
  it("finds Hinglish spellings", () => {
    expect(names("panir")).toEqual(expect.arrayContaining(["Paneer Tikka", "Palak Paneer"]));
    expect(names("biriyani")).toEqual(expect.arrayContaining(["Chicken Biryani", "Mutton Biryani"]));
    expect(names("butter chiken")).toContain("Butter Chicken");
    expect(names("nan")).toEqual(expect.arrayContaining(["Garlic Naan", "Butter Naan"]));
  });
  it("finds Devanagari and English words", () => {
    expect(names("पनीर")).toEqual(expect.arrayContaining(["Paneer Tikka", "Palak Paneer"]));
    expect(names("tea")).toEqual(["Masala Chai"]);
    expect(names("बिरयानी")).toContain("Chicken Biryani");
  });
  it("finds initials", () => {
    expect(names("bc")[0]).toBe("Butter Chicken");
    expect(names("gn")[0]).toBe("Garlic Naan");
  });
  it("keeps plain substring matches and rejects nonsense", () => {
    expect(names("tikka")).toEqual(["Paneer Tikka"]);
    expect(names("pizza")).toEqual([]);
    expect(dishScore("Masala Chai", "")).toBe(0);
  });
});

describe("search by POS quick-code (the number on the card)", () => {
  const dishes = Array.from({ length: 25 }, (_, i) => ({ id: `d${i + 1}` }));
  const codeOf = new Map(dishes.map((d, i) => [d.id, String(i + 1).padStart(2, "0")]));
  const ids = (q: string) => (searchByCode(dishes, q, codeOf) ?? []).map((d) => d.id);
  it("is not a code search for words or mixed text", () => {
    expect(searchByCode(dishes, "paneer", codeOf)).toBeNull();
    expect(searchByCode(dishes, "7up", codeOf)).toBeNull();
    expect(searchByCode(dishes, "", codeOf)).toBeNull();
  });
  it("finds the dish with that number, with or without the leading zero", () => {
    expect(ids("7")[0]).toBe("d7");
    expect(ids("07")).toEqual(["d7"]);
    expect(ids("12")).toEqual(["d12"]);
  });
  it("shows only that dish, not the codes that start with the same digit (1 is not 10..19)", () => {
    expect(ids("1")).toEqual(["d1"]);
    expect(ids("01")).toEqual(["d1"]);
    expect(ids("9")).toEqual(["d9"]);
  });
  it("finds nothing for a number past the menu", () => {
    expect(ids("99")).toEqual([]);
  });
});
