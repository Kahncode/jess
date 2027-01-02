import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";

import { MarkdownField } from "@/components/markdown-field";

function Notes() {
  const [value, setValue] = useState("");
  return <MarkdownField label="Notes" value={value} onChange={setValue} />;
}

const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

it("previews what is typed, and keeps it and the place in it", () => {
  render(<Notes />);
  press("Preview");
  expect(screen.getByText("Nothing written yet.")).toBeVisible();
  expect(screen.queryByRole("textbox")).toBeNull();

  press("Write");
  const area = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Notes, in Markdown" });
  fireEvent.change(area, { target: { value: "- [x] Measure the cupboard" } });
  area.setSelectionRange(6, 13);
  press("Preview");
  expect(screen.getByRole("listitem")).toHaveTextContent("Measure the cupboard");
  // Shown, never ticked
  expect(screen.getByRole("img", { name: "Done" })).toBeVisible();
  expect(screen.queryByRole("checkbox")).toBeNull();

  press("Write");
  const again = screen.getByRole<HTMLTextAreaElement>("textbox");
  expect(again).toHaveValue("- [x] Measure the cupboard");
  expect([again.selectionStart, again.selectionEnd]).toEqual([6, 13]);
});
