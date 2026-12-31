import { expect, test } from "vitest";
import { copyText } from "./citations";

test("a copied answer has plain numbers and says what they stand for", () => {
  const citations = [
    { source_id: "S7", document_title: "Handbook", page_start: 3, page_end: 4 },
    { source_id: "S2", document_title: "Rules" },
  ];
  expect(copyText("Twenty days [S7]. Trains too [S2][S7].", citations)).toBe(
    "Twenty days [1]. Trains too [2][1].\n\nSources:\n[1] Handbook, pages 3–4\n[2] Rules",
  );
});

test("a source that can't be opened any more isn't named", () => {
  expect(copyText("Yes [S1].", [{ source_id: "S1" }])).toContain("[1] a document you can no longer open");
});

test("an answer without sources stays as it is", () => {
  expect(copyText("Your documents don't answer this.", [])).toBe("Your documents don't answer this.");
});
