// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnswerText, SourceCards } from "./answer";
import type { Citation } from "./stream";

afterEach(cleanup);

const source = (id: string, more: Partial<Citation> = {}): Citation => ({
  source_id: id,
  available: true,
  deleted: false,
  document_id: "d",
  document_title: `Doc ${id}`,
  heading: "Leave",
  page_start: 2,
  page_end: 3,
  snippet: "",
  ...more,
});

describe("AnswerText", () => {
  it("numbers sources by first mention and opens them", () => {
    const onOpen = vi.fn();
    render(
      <AnswerText
        text="First [S4]. **Then** [S2], again [S4]. `[S2]`"
        citations={[source("S2"), source("S4")]}
        onOpen={onOpen}
      />,
    );
    const buttons = screen.getAllByRole("button");
    expect(buttons.map((button) => button.textContent)).toEqual(["1", "2", "1"]);
    expect(screen.getByText("[S2]").tagName).toBe("CODE");
    fireEvent.click(screen.getByRole("button", { name: "Source 2: Doc S2" }));
    expect(onOpen).toHaveBeenCalledWith("S2");
  });

  it("can't be opened while it is written, or without access", () => {
    const { rerender } = render(<AnswerText text="Yes [S1]." />);
    expect(screen.queryByRole("button")).toBeNull();
    const gone = { source_id: "S1", available: false } as Citation;
    rerender(<AnswerText text="Yes [S1]." citations={[gone]} onOpen={() => {}} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("1")).toBeTruthy();
  });

  it("lets no HTML, image or link through", () => {
    const { container } = render(
      <AnswerText
        text={
          'Hi <img src=x onerror=alert(1)> <script>alert(1)</script> ![p](https://evil.test/a.png) [click](javascript:alert(1)) https://evil.test'
        }
      />,
    );
    expect(container.querySelector("img, script, a, iframe")).toBeNull();
    expect(container.textContent).toContain("click");
  });
});

describe("SourceCards", () => {
  it("shows where each passage is, and says when one is gone", () => {
    render(
      <SourceCards
        text="A [S2]. B [S1]."
        citations={[{ source_id: "S1", available: false } as Citation, source("S2")]}
        onOpen={() => {}}
      />,
    );
    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items[0]).toBe("1Doc S2Leave · pages 2–3");
    expect(items[1]).toContain("This source is no longer available to you");
  });

  it("says when a source was deleted", () => {
    const deleted = { source_id: "S1", available: false, deleted: true } as Citation;
    render(<SourceCards text="A [S1]." citations={[deleted]} onOpen={() => {}} />);
    expect(screen.getByRole("listitem").textContent).toContain("This source was deleted");
  });
});
