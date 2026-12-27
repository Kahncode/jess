import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { Command } from "@/components/command";

function clipboard(writeText: (text: string) => Promise<void>) {
  vi.stubGlobal("navigator", { clipboard: { writeText } });
}
afterEach(() => {
  vi.unstubAllGlobals();
});

it("copies the text and says so", async () => {
  const writeText = vi.fn(() => Promise.resolve());
  clipboard(writeText);
  render(<Command>jess update</Command>);
  fireEvent.click(screen.getByRole("button", { name: "Copy" }));
  expect(await screen.findByText("Copied")).toBeInTheDocument();
  expect(writeText).toHaveBeenCalledWith("jess update");
});

it("selects the text when the browser refuses to copy", async () => {
  clipboard(() => Promise.reject(new Error("refused")));
  render(<Command>jess update</Command>);
  fireEvent.click(screen.getByRole("button", { name: "Copy" }));
  await waitFor(() => {
    expect(getSelection()?.toString()).toBe("jess update");
  });
  expect(screen.queryByText("Copied")).toBeNull();
});
