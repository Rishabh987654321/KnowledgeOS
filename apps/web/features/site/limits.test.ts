import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { LIMITS } from "./limits";

it("promises the same limits as the API enforces", () => {
  const config = readFileSync("../api/app/core/config.py", "utf8");
  const real = (name: string) => Number(config.match(new RegExp(`${name}: int = Field\\(default=(\\d+)`))?.[1]);
  expect(LIMITS).toEqual({
    fileMegabytes: real("max_upload_size_mb"),
    documents: real("max_documents_per_tenant"),
    questionsPerPerson: real("max_chats_per_user_day"),
    questionsPerOrganization: real("max_chats_per_tenant_day"),
  });
});
