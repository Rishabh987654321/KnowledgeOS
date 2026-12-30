import { expect, test } from "vitest";
import type { AuditEntry } from "./api";
import { describe } from "./wording";

const entry = (action: string, values: Partial<AuditEntry> = {}): AuditEntry => ({
  id: "1",
  created_at: "2026-12-30T00:00:00Z",
  actor_email: "a@b.test",
  action,
  target_type: action.split(".")[0],
  target_id: "2",
  target_name: null,
  details: {},
  ...values,
});

test("says what happened, with a name only when there is one", () => {
  expect(describe(entry("document.uploaded", { target_name: "Leave" }))).toBe("Uploaded “Leave”");
  expect(describe(entry("document.uploaded"))).toBe("Uploaded a document");
  expect(
    describe(
      entry("collection.access_granted", {
        target_name: "Pay",
        details: { level: "read", person: "x@y.test" },
      }),
    ),
  ).toBe("Gave x@y.test read access to “Pay”");
});

test("an action added later still shows", () => {
  expect(describe(entry("robot.started"))).toBe("robot.started");
});
