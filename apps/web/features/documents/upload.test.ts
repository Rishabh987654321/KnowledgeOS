import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import { canRetry, FileUpload } from "./upload";

let calls: string[];
let answers: Record<string, () => Response>;
let storageStatus: number;

const json = (body: unknown, status = 200) => () => Response.json(body, { status });
const failure = (code: string, status: number) => json({ error: { code, message: code } }, status);
const started = (id: string, minutes = 10) =>
  json({
    version_id: id,
    upload_url: `https://storage.test/${id}`,
    headers: { "Content-Type": "application/pdf" },
    expires_at: new Date(Date.now() + minutes * 60_000).toISOString(),
  });

class FakeRequest {
  upload: { onprogress?: (event: object) => void } = {};
  status = 0;
  onload?: () => void;
  onerror?: () => void;
  open(method: string, url: string) {
    calls.push(`${method} ${url}`);
  }
  setRequestHeader() {}
  send() {
    this.upload.onprogress?.({ lengthComputable: true, loaded: 1, total: 2 });
    this.status = storageStatus;
    if (storageStatus) this.onload?.();
    else this.onerror?.();
  }
}

beforeEach(() => {
  calls = [];
  storageStatus = 200;
  answers = { "/uploads": started("one"), "/complete": json({}) };
  vi.stubGlobal("XMLHttpRequest", FakeRequest);
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push(`${init.method} ${url}`);
    return Object.entries(answers).find(([end]) => url.endsWith(end))![1]();
  });
});
afterEach(() => vi.unstubAllGlobals());

const upload = () => new FileUpload("acme", { collectionId: "c1" }, new File(["x"], "a.pdf"));
const START = "POST /api/v1/orgs/acme/documents/uploads";
const PUT = "PUT https://storage.test/one";
const COMPLETE = `${START}/one/complete`;

test("starts, sends straight to storage, then completes", async () => {
  const progress = vi.fn();
  await upload().run(progress);
  expect(calls).toEqual([START, PUT, COMPLETE]);
  expect(progress).toHaveBeenCalledWith(50);
});

test.each([0, 403, 500])("a retry after storage answers %i continues the same upload", async (status) => {
  const file = upload();
  storageStatus = status;
  await expect(file.run(() => {})).rejects.toThrow("interrupted");
  storageStatus = 200;
  await file.run(() => {});
  expect(calls.filter((call) => call === START)).toHaveLength(1);
});

test("a retry after the server is unavailable continues the same upload", async () => {
  const file = upload();
  answers["/complete"] = failure("storage_unavailable", 503);
  await expect(file.run(() => {})).rejects.toThrow();
  answers["/complete"] = json({});
  await file.run(() => {});
  expect(calls.filter((call) => call === START)).toHaveLength(1);
});

test("an expired link or upload starts again", async () => {
  const file = upload();
  answers["/uploads"] = started("one", -1);
  answers["/complete"] = failure("upload_expired", 409);
  await expect(file.run(() => {})).rejects.toThrow();
  await expect(file.run(() => {})).rejects.toThrow();
  expect(calls.filter((call) => call === START)).toHaveLength(2);
});

test("an empty file never leaves the browser", async () => {
  const empty = new FileUpload("acme", { collectionId: "c1" }, new File([], "a.pdf"));
  await expect(empty.run(() => {})).rejects.toThrow("empty");
  expect(calls).toEqual([]);
});

test("offers a retry only where it can help", () => {
  expect(canRetry(new ApiError(415, "unsupported_file_type", ""))).toBe(false);
  expect(canRetry(new ApiError(413, "file_too_large", ""))).toBe(false);
  expect(canRetry(new ApiError(503, "storage_unavailable", ""))).toBe(true);
  expect(canRetry(new ApiError(429, "quota_exceeded", ""))).toBe(true);
});
