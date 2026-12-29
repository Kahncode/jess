// A screen's own links, for one that writes plain addresses, such as Today's rows: the router follows them without loading the page again.

import { useRouter } from "@tanstack/react-router";
import type { MouseEvent } from "react";

/** The click handler of the element around them. */
export function useFollow() {
  const router = useRouter();
  return (event: MouseEvent) => {
    const href = (event.target as Element).closest("a")?.getAttribute("href");
    if (!href?.startsWith("/") || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    void router.navigate({ href });
  };
}
