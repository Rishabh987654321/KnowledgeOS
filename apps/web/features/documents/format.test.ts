import { expect, test } from "vitest";
import { formatSize } from "./format";

test.each([
  [500, "500 B"],
  [2048, "2 KB"],
  [1024 * 1024 * 1.5, "1.5 MB"],
])("%i bytes is %s", (bytes, shown) => expect(formatSize(bytes)).toBe(shown));
