import { describe, expect, it } from "vitest";
import { workspacePath, workspaceSlug } from "./workspace-address";

const at = (host: string, pathSlug: string, workspaceDomain?: string) =>
  workspaceSlug({ host, pathSlug, appHost: "app.kos.test", workspaceDomain });

describe("workspacePath", () => {
  it("builds links", () => {
    expect(workspacePath("acme")).toBe("/org/acme");
    expect(workspacePath("acme", "chat/1")).toBe("/org/acme/chat/1");
  });
});

describe("workspaceSlug", () => {
  it("reads the path today, whatever the host", () => {
    expect(at("localhost:3000", "acme")).toBe("acme");
  });

  it.each(["", "a", "ab", "Acme", "-acme", "acme-", "a_b", "a.b", "a/b", "a".repeat(41), "%61cme"])(
    "refuses %j",
    (slug) => expect(at("app.kos.test", slug)).toBeNull(),
  );

  it("accepts a subdomain once there is a domain", () => {
    expect(at("acme.kos.test", "acme", "kos.test")).toBe("acme");
    expect(at("app.kos.test", "acme", "kos.test")).toBe("acme");
  });

  it.each([
    ["globex.kos.test", "another organization's subdomain"],
    ["acme.kos.test.evil.test", "a longer domain"],
    ["acme-kos.test", "a lookalike"],
    ["x.acme.kos.test", "one level too deep"],
    ["kos.test", "no subdomain"],
    ["evil.test", "another site"],
  ])("refuses %s: %s", (host) => expect(at(host, "acme", "kos.test")).toBeNull());
});
