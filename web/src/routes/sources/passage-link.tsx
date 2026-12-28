// The way to where something was said: the passage in its file, or its thread in Gmail, in another tab.

import { useRouter } from "@tanstack/react-router";
import type { MouseEvent } from "react";

import { pageAt } from "@/routes/inbox/mail-data";
import type { PassageOf } from "@/routes/sources/data";
import { isFile } from "@/routes/sources/words";

export function PassageLink({
  passage,
  about,
  children,
}: {
  passage: PassageOf;
  /** What came from it, for its name: "Open the passage: Pay the deposit". */
  about: string;
  children: string;
}) {
  const router = useRouter();
  const file = isFile(passage);
  const page = file ? passage.link : pageAt(passage.link);
  if (!page) return children;
  const open = (event: MouseEvent) => {
    if (!file || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    void router.navigate({ href: page });
  };
  return (
    <a
      className="link num"
      href={page}
      aria-label={`${children}. Open where it was said: ${about}`}
      onClick={open}
      {...(!file && { target: "_blank", rel: "noopener noreferrer" })}
    >
      {children}
    </a>
  );
}
