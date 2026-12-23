// A component's class can set a display, which beats the browser's own rule that hides a closed dialog: checked with the
// app's stylesheet, which no other component test loads.
import { render } from "@testing-library/react";
import { expect, it } from "vitest";

import { ConfirmDialog } from "@/components/confirm";
import styles from "@/styles/index.css?inline";

it("is shown only while it is open", () => {
  const confirm = (open: boolean) => (
    <>
      <style>{styles}</style>
      <ConfirmDialog
        open={open}
        title="Remove this passkey?"
        text="It can't sign in any more."
        confirm="Remove"
        keep="Keep it"
        onConfirm={() => undefined}
        onClose={() => undefined}
      />
    </>
  );
  const { container, rerender } = render(confirm(false));
  const display = () => {
    const dialog = container.querySelector("dialog");
    return dialog && getComputedStyle(dialog).display;
  };
  expect(display()).toBe("none");
  rerender(confirm(true));
  // The card's own display: the stylesheet is applied
  expect(display()).toBe("grid");
  rerender(confirm(false));
  expect(display()).toBe("none");
});
