import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

/** Chrome 101 (the last Chrome on Android 9 tablets) gives <button> `align-items: flex-start`: a dish card (a button used as a flex column) then
 *  shrinks its photo block to 0 x 0. Keep the base rule and the explicit class on the card. */
describe("buttons used as flex columns on an older Chrome", () => {
  const css = readFileSync(new URL("./globals.css", import.meta.url), "utf8");
  const card = readFileSync(new URL("../components/pos/menu-item-card.tsx", import.meta.url), "utf8");
  it("the base layer sets button { align-items: normal }", () => {
    const base = css.slice(css.indexOf("@layer base"), css.indexOf("@layer utilities"));
    expect(base).toMatch(/button\s*\{\s*align-items:\s*normal;\s*\}/);
  });
  it("the dish card button stretches its children on its own", () => {
    expect(card).toMatch(/className="flex flex-1 flex-col items-stretch /);
  });
});
