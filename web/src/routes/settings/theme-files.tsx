// The draft's files (setup-theme.js): each with its size and Remove, and a place to drop more or choose them. An upload
// is the file as it is, one request each; what Jess refuses says why under the place.

import { useQueryClient } from "@tanstack/react-query";
import { type DragEvent, useRef, useState } from "react";

import { api, ApiError, type Schemas, send } from "@/api/client";
import { ActionIcon } from "@/components/icon";
import { Line, Lines, Warning } from "@/components/surfaces";
import { withKey } from "@/lib/api";
import { themeQuery } from "@/shell/queries";

type ThemeView = Schemas["ThemeView"];

// What the API takes: CSS, fonts and images (jess/theme.py)
const ACCEPT = ".css,.woff2,.woff,.ttf,.otf,.png,.jpg,.jpeg,.gif,.webp,.avif";

/** 4 kB, 1.2 MB: a file's size, as the mockup writes it. */
function size(bytes: number): string {
  if (bytes < 1_000_000) return `${String(Math.max(1, Math.round(bytes / 1000)))} kB`;
  return `${String(Math.round(bytes / 100_000) / 10)} MB`;
}

async function upload(file: File): Promise<ThemeView> {
  const content = await file.arrayBuffer();
  const response = await withKey((headers) =>
    fetch(`/api/theme/draft/${encodeURIComponent(file.name)}`, {
      method: "PUT",
      credentials: "same-origin",
      headers: {
        ...headers,
        Accept: "application/json",
        "Content-Type": "application/octet-stream",
      },
      body: content,
    }),
  );
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (body as { error?: string } | null)?.error ?? null;
    throw new ApiError(response.status, error, body);
  }
  return body as ThemeView;
}

function why(name: string, error: unknown): string {
  const detail =
    error instanceof ApiError ? (error.body as { detail?: unknown } | null)?.detail : null;
  return typeof detail === "string" ? detail : `I couldn't add ${name}. Try again in a moment.`;
}

function useFiles() {
  const queryClient = useQueryClient();
  const [refused, setRefused] = useState<string[]>([]);
  const shown = (view: ThemeView) => queryClient.setQueryData(themeQuery.queryKey, view);

  const add = async (files: readonly File[]) => {
    const reasons: string[] = [];
    for (const file of files) {
      try {
        shown(await upload(file));
      } catch (error) {
        reasons.push(why(file.name, error));
      }
    }
    setRefused(reasons);
  };
  const remove = async (name: string) => {
    shown(
      await send((init) =>
        api.DELETE("/api/theme/draft/{name}", { params: { path: { name } }, ...init }),
      ),
    );
  };
  return { refused, add, remove };
}

/** The place to drop files, or choose them. */
export function DropFiles({ onFiles }: { onFiles: (files: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    onFiles([...event.dataTransfer.files]);
  };
  return (
    <div
      className="drop"
      data-over={over || undefined}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => {
        setOver(false);
      }}
      onDrop={drop}
    >
      <p>Drop CSS files here, with the fonts and images they use</p>
      <button type="button" className="btn" onClick={() => input.current?.click()}>
        Choose files
      </button>
      <input
        ref={input}
        type="file"
        multiple
        accept={ACCEPT}
        hidden
        aria-label="Choose files"
        onChange={(event) => {
          onFiles([...(event.target.files ?? [])]);
          event.target.value = "";
        }}
      />
    </div>
  );
}

/** The draft's files, then the place to add more. */
export function DraftFiles({ files }: { files: ThemeView["draft"] }) {
  const { refused, add, remove } = useFiles();
  return (
    <>
      {files.length > 0 && (
        <Lines>
          {files.map((file) => (
            <Line
              key={file.name}
              main={file.name}
              end={
                <>
                  <span className="small muted num">{size(file.size)}</span>
                  <button
                    type="button"
                    className="btn sm p-square"
                    aria-label={`Remove ${file.name}`}
                    onClick={() => void remove(file.name)}
                  >
                    <ActionIcon action="delete" />
                  </button>
                </>
              }
            />
          ))}
        </Lines>
      )}
      <DropFiles onFiles={(chosen) => void add(chosen)} />
      {refused.length > 0 && <Warning>{refused.join(" ")}</Warning>}
    </>
  );
}
