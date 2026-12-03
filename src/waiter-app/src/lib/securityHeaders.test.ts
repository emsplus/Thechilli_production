import { describe, expect, it } from "vitest";
import { securityHeaders } from "../../next.config";

describe("security headers", () => {
  const policy = () => securityHeaders({ production: true, apiBase: "https://api.example.in" }).find((h) => h.key === "Permissions-Policy")!.value;
  it("lets this app (and only this app) use WebUSB: the USB printer hub needs requestDevice", () => {
    expect(policy()).toContain("usb=(self)");
    expect(policy()).not.toMatch(/usb=\(\*\)/);
    expect(policy()).not.toContain("usb=()");
  });
  it("keeps the other powerful features closed", () => {
    expect(policy()).toContain("geolocation=()");
    expect(policy()).toContain("payment=()");
  });
});
