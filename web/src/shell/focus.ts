// The focus of a small form that opens in a page.

import { useEffect, useRef } from "react";

/** The focus goes into the form when it opens, and back to where it was when it closes. */
export function useFocusInside() {
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    const before = document.activeElement;
    form.current?.querySelector<HTMLElement>("button, input")?.focus();
    return () => {
      if (before instanceof HTMLElement) before.focus();
    };
  }, []);
  return form;
}
