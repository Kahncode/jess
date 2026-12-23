import { useEffect, useRef, useState } from "react";

import { ActionIcon } from "@/components/icon";

const COPIED_MS = 2000;

/** Text to take elsewhere as it is: a command for the server, an address, a message. Its corner copies it. */
export function Command({ children, wrap }: { children: string; wrap?: boolean | undefined }) {
  const text = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => {
      setCopied(false);
    }, COPIED_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [copied]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(children);
      setCopied(true);
    } catch {
      // The browser refused: select it, ready to copy by hand
      if (text.current) getSelection()?.selectAllChildren(text.current);
    }
  };

  return (
    <div className="command-box">
      <pre ref={text} className={wrap ? "command wrap" : "command"}>
        {children}
      </pre>
      <button
        type="button"
        className="copy"
        aria-label="Copy"
        title="Copy"
        onClick={() => void copy()}
      >
        <ActionIcon action={copied ? "confirm" : "copy"} />
      </button>
      <span className="sr-only" aria-live="polite">
        {copied ? "Copied" : ""}
      </span>
    </div>
  );
}
