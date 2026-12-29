// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Providers } from "@/app/providers";
import { HealthStatus } from "./health-status";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubHealth(status: { live: number; ready: number }) {
  vi.stubGlobal("fetch", (url: string) =>
    Promise.resolve(
      new Response("{}", { status: url.endsWith("/live") ? status.live : status.ready }),
    ),
  );
}

it("shows both parts working", async () => {
  stubHealth({ live: 200, ready: 200 });
  render(<HealthStatus />, { wrapper: Providers });
  expect(screen.getAllByText("Checking")).toHaveLength(2);
  expect(await screen.findAllByText("Working")).toHaveLength(2);
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

it("explains a database failure and recovers when checked again", async () => {
  stubHealth({ live: 200, ready: 503 });
  render(<HealthStatus />, { wrapper: Providers });
  expect(await screen.findByText(/can't reach the database/)).toBeVisible();
  stubHealth({ live: 200, ready: 200 });
  fireEvent.click(screen.getByRole("button", { name: "Check again" }));
  await waitFor(() => expect(screen.getAllByText("Working")).toHaveLength(2));
});
