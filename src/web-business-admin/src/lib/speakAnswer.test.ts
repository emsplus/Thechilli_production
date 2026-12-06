import { describe, expect, it } from "vitest";
import { plainForSpeech } from "./speakAnswer";

describe("plainForSpeech", () => {
  it("drops markdown marks and list bullets", () => {
    expect(plainForSpeech("**Today:** 12 orders\n- Dine-in 8\n- Takeaway 4")).toBe("Today: 12 orders. Dine-in 8. Takeaway 4");
  });
});
