import { describe, expect, it } from "vitest";
import { contentPolicy } from "./content-policy";

const options = {
  nonce: "abc",
  storageUrl: "https://files.test/bucket",
  https: true,
  development: false,
};

describe("contentPolicy", () => {
  it("runs no script without the page's own nonce", () => {
    const script = contentPolicy(options).split("; ").find((part) => part.startsWith("script-src"));
    expect(script).toBe("script-src 'self' 'nonce-abc' 'strict-dynamic'");
  });

  it("talks only to this site and to storage", () => {
    expect(contentPolicy(options)).toContain("connect-src 'self' https://files.test;");
  });

  it("loosens nothing outside development", () => {
    expect(contentPolicy(options)).not.toMatch(/unsafe-eval|style-src [^;]*unsafe-inline/);
    expect(contentPolicy({ ...options, development: true })).toContain("'unsafe-eval'");
  });
});
