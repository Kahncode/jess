// What a reply opened for you (features §19b): it opened at once if you followed the reply, and stays as a link under it.

import { useRouter } from "@tanstack/react-router";

import type { Message } from "./data";
import { ours } from "./use-go-there";

export function OpenedView({ work }: Pick<Message, "work">) {
  const router = useRouter();
  const to = ours(work?.opens);
  if (!to) return null;
  const called = new URLSearchParams(to.split("?")[1]).get("called");
  return (
    <a
      className="link small"
      href={to}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey) return;
        event.preventDefault();
        router.history.push(to);
      }}
    >
      {called ? `Open “${called}”` : "Open the view"}
    </a>
  );
}
