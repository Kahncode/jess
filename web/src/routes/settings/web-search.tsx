// Settings, Tools and models, Tools (setup-notices.js; tech §5.4, §5.5): what searches the web, Jess itself, for free, or the
// model provider, paid; and where Jess goes out from.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Option } from "@/components/decision";
import { Line, Lines, Warning } from "@/components/surfaces";
import { refusalText, useChangeSettings } from "@/routes/settings/data";
import { WhereOut } from "@/routes/settings/home-route-row";
import { Section } from "@/routes/settings/section";
import { settingsQuery } from "@/shell/queries";

type Searcher = Schemas["WebSearch"];

const TITLE = "Web search";
const SEARCHERS: { id: Searcher; label: string; line: string; note: string }[] = [
  {
    id: "jess",
    label: "I search by myself",
    line: "Free, no key",
    note: "I search by myself. Free, no key",
  },
  {
    id: "provider",
    label: "Your model provider searches",
    line: "Paid with your key there, and counted in the month's costs",
    note: "Your model provider searches. Paid with your key there, and counted in the month's costs",
  },
];

function WebSearch({ used }: { used: Searcher }) {
  const change = useChangeSettings();
  const [open, setOpen] = useState(false);
  const [refused, setRefused] = useState("");
  const pick = (picked: Searcher) => {
    setRefused("");
    if (picked === used) {
      setOpen(false);
      return;
    }
    change({ web_search: picked })
      .then(() => {
        setOpen(false);
      })
      .catch((error: unknown) => {
        setRefused(refusalText(error, {}));
      });
  };
  return (
    <div>
      <Line
        main={TITLE}
        note={SEARCHERS.find(({ id }) => id === used)?.note}
        end={
          <Button
            small
            action="edit"
            aria-expanded={open}
            aria-label={`Change: ${TITLE}`}
            onClick={() => {
              setOpen(!open);
            }}
          >
            Change
          </Button>
        }
      />
      {refused && <Warning>{refused}</Warning>}
      {open && (
        <div className="picker" role="group" aria-label={TITLE}>
          <div className="opts">
            {SEARCHERS.map(({ id, label, line }) => (
              <Option
                key={id}
                choice={{ id, label, line }}
                pressed={id === used}
                onPress={() => {
                  pick(id);
                }}
              />
            ))}
          </div>
          <div>
            <Button
              action="close"
              onClick={() => {
                setOpen(false);
              }}
            >
              Leave it
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

export function Tools() {
  const { data: settings } = useQuery(settingsQuery);
  if (!settings) return null;
  return (
    <Section title="Tools">
      <Lines>
        <WebSearch used={settings.web_search} />
        <WhereOut />
      </Lines>
    </Section>
  );
}
