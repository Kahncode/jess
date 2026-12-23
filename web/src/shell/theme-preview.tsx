// The bar of a theme's preview (setup-theme.js), in the frame, whichever screen is open: how long until it goes back,
// Back to before and Keep. The preview itself, and its timer, are src/lib/theme.ts.

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { endPreview, setLiveTheme, useThemeState } from "@/lib/theme";
import { themeQuery } from "@/shell/queries";
import { useSay, useWrite } from "@/shell/undo-context";

function useSecondsLeft(until: number) {
  const left = () => Math.max(0, Math.ceil((until - Date.now()) / 1000));
  const [seconds, setSeconds] = useState(left);
  useEffect(() => {
    // Only what the bar says: going back is the theme's own timer
    const tick = setInterval(() => {
      setSeconds(left());
    }, 250);
    return () => {
      clearInterval(tick);
    };
  });
  return seconds;
}

function PreviewBar({ until }: { until: number }) {
  const seconds = useSecondsLeft(until);
  const write = useWrite();
  const say = useSay();
  const queryClient = useQueryClient();
  const [keeping, setKeeping] = useState(false);

  const keep = async () => {
    setKeeping(true);
    try {
      const kept = await write((init) => api.POST("/api/theme/keep", init));
      queryClient.setQueryData(themeQuery.queryKey, kept.value);
      setLiveTheme(kept.value.live?.kept_at ?? null, kept.value.live?.theme_json);
      endPreview();
    } catch {
      say("I couldn't keep this theme, so the one before stays");
    } finally {
      setKeeping(false);
    }
  };

  return (
    <div className="theme-preview" role="status">
      <span className="num grow">Previewing. Back to before in {seconds} s</span>
      <button type="button" className="btn sm" onClick={endPreview}>
        Back to before
      </button>
      <button
        type="button"
        className="btn sm primary"
        disabled={keeping}
        onClick={() => void keep()}
      >
        Keep
      </button>
    </div>
  );
}

/** The bar of a preview, while there is one. */
export function ThemePreview() {
  const { previewUntil } = useThemeState();
  return previewUntil === null ? null : <PreviewBar key={previewUntil} until={previewUntil} />;
}
