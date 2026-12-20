// Settings → Theme (setup-theme.js; features §23, tech §1.19): light or dark, and the user's own theme: its files,
// Preview, Keep, and on or off. Light or dark is this device's, under the key public/mode.js reads.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { api, type Schemas } from "@/api/client";
import { Segmented } from "@/components/segmented";
import { Command, Line, Lines } from "@/components/surfaces";
import { previewTheme, useThemeState } from "@/lib/theme";
import { DraftFiles } from "@/routes/settings/theme-files";
import { useFormat } from "@/shell/format";
import { settingsQuery, themeQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

// The key public/mode.js reads before the first paint
const MODE_KEY = "jess-mode";
const YOURS =
  "Your own look, in CSS. It can change anything you see, so how readable it is is up to you.";

function Section({
  title,
  about,
  children,
}: {
  title: string;
  about?: string;
  children: ReactNode;
}) {
  return (
    <section className="sec">
      <div>
        <h2>{title}</h2>
        {about && <p className="muted">{about}</p>}
      </div>
      {children}
    </section>
  );
}

function Mode() {
  const [mode, setMode] = useState(document.documentElement.dataset.mode ?? "light");
  const choose = (chosen: string) => {
    document.documentElement.dataset.mode = chosen;
    try {
      localStorage.setItem(MODE_KEY, chosen);
    } catch {
      // Without storage, the choice holds until the page is loaded again
    }
    setMode(chosen);
  };
  return (
    <Section title="Light or dark">
      <div>
        <Segmented
          label="Light or dark"
          segments={[
            { id: "light", label: "Light" },
            { id: "dark", label: "Dark" },
          ]}
          value={mode}
          onChange={choose}
        />
      </div>
    </Section>
  );
}

function UseMyTheme({
  live,
  on,
}: {
  live: NonNullable<Schemas["ThemeView"]["live"]>;
  on: boolean;
}) {
  const format = useFormat();
  const write = useWrite();
  const turn = () =>
    void write((init) =>
      // Only what changes: the generated type calls a field with a default required, the API doesn't
      api.PATCH("/api/settings", {
        body: { theme_enabled: !on } as Schemas["ChangeSettings"],
        ...init,
      }),
    );
  return (
    <Lines>
      <Line
        main="Use my theme"
        note={`Kept on ${format.date(live.kept_at)}`}
        end={
          <button
            type="button"
            className="switch"
            role="switch"
            aria-checked={on}
            aria-label="Use my theme"
            onClick={turn}
          />
        }
      />
    </Lines>
  );
}

function NextVersion({ files }: { files: Schemas["ThemeView"]["draft"] }) {
  const previewing = useThemeState().previewUntil !== null;
  const ready = files.some((file) => file.name === "theme.css");
  return (
    <Section title="Next version">
      <DraftFiles files={files} />
      {files.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn primary"
            disabled={!ready || previewing}
            onClick={() => {
              previewTheme();
            }}
          >
            Preview
          </button>
          <span className="small muted">
            {ready ? "Nothing changes until you press Keep." : "A theme starts from its theme.css."}
          </span>
        </div>
      )}
    </Section>
  );
}

export function ThemeSettings() {
  const { data: theme } = useQuery(themeQuery);
  const { data: settings } = useQuery(settingsQuery);
  if (!theme || !settings) return null;
  const { live, draft } = theme;
  return (
    <div className="cols">
      <div className="page">
        <Section title="Your theme" about={YOURS}>
          {live ? (
            <UseMyTheme live={live} on={settings.theme_enabled} />
          ) : (
            !draft.length && <DraftFiles files={[]} />
          )}
        </Section>
        {(live ?? draft.length > 0) && <NextVersion files={draft} />}
      </div>
      <div className="page">
        <Mode />
        <Section title="If it goes wrong">
          <p>
            A preview goes back by itself after 15 seconds. If a theme you kept hides something you
            need, add this to Jess&apos;s address:
          </p>
          <Command>?theme=off</Command>
        </Section>
      </div>
    </div>
  );
}
