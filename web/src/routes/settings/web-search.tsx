// Settings, Tools and models, Tools (setup-notices.js; tech §5.4, §5.5): what searches the web, Jess itself, for free, the
// model provider, paid, or the tools of a connection you pick; and where Jess goes out from.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { Button } from "@/components/button";
import { Option } from "@/components/decision";
import { Line, Lines, Warning } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { useChangeSettings } from "@/routes/settings/data";
import { WhereOut } from "@/routes/settings/home-route-row";
import { Section } from "@/routes/settings/section";
import { type Service, serviceRefusal, servicesQuery } from "@/routes/settings/services-data";
import { readAgain } from "@/shell/live";
import { settingsQuery } from "@/shell/queries";

type Searcher = Schemas["WebSearch"];

const TITLE = "Web search";
const SEARCHERS: { id: Exclude<Searcher, "connection">; label: string; line: string }[] = [
  { id: "jess", label: "I search by myself", line: "Free, no key" },
  {
    id: "provider",
    label: "Your model provider searches",
    line: "Paid with your key there, and counted in the month's costs",
  },
];

/** What a service can search with: what only reads, and you allowed. */
const readsWith = ({ tools }: Service) =>
  tools.filter(({ acts, on, state }) => !acts && on && state === "accepted");

const searching = (services: readonly Service[]) =>
  services.flatMap(({ tools }) => tools.filter(({ searches }) => searches).map(({ id }) => id));

function noteOf(used: Searcher, services: readonly Service[]): string {
  const own = SEARCHERS.find(({ id }) => id === used);
  if (own) return `${own.label}. ${own.line}`;
  const names = services.filter((each) => searching([each]).length).map(({ name }) => name);
  return `${names.join(" and ") || "A connection"} searches. What it costs is between you and it`;
}

function useSearcher(used: Searcher, onDone: () => void) {
  const client = useQueryClient();
  const change = useChangeSettings();
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const run = (write: () => Promise<unknown>, then: () => void) => {
    if (busy) return;
    setRefused("");
    setBusy(true);
    write()
      .then(then)
      .catch((error: unknown) => {
        setRefused(serviceRefusal(error));
      })
      .finally(() => {
        setBusy(false);
      });
  };
  const withTools = async (tool_ids: string[]) => {
    await send((init) => api.PUT("/api/mcp/search", { body: { tool_ids }, ...init }));
    await readAgain(client, servicesQuery.queryKey, settingsQuery.queryKey);
  };
  return {
    refused,
    pick: (picked: Exclude<Searcher, "connection">) => {
      if (picked === used) onDone();
      else
        run(async () => {
          // Its tools stop searching with it: what is picked is what searches
          if (used === "connection") await withTools([]);
          if (used !== "connection" || picked !== "jess") await change({ web_search: picked });
        }, onDone);
    },
    use: (tool_ids: string[]) => {
      run(
        () => withTools(tool_ids),
        () => undefined,
      );
    },
  };
}

/** A service as what searches: with one tool that reads, a press is enough; with more, you say which. */
function ServiceSearch({
  service,
  used,
  onUse,
}: {
  service: Service;
  used: readonly string[];
  onUse: (toolIds: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const tools = readsWith(service);
  const [only] = tools;
  const mine = used.filter((id) => tools.some((tool) => tool.id === id));
  if (!only) return null;
  return (
    <>
      <Option
        choice={{
          id: service.id,
          label: `${service.name} searches`,
          line: "With the tools you pick, one of your connections",
        }}
        pressed={mine.length > 0}
        onPress={() => {
          if (tools.length > 1) setOpen(!open);
          else if (!mine.length) onUse([only.id]);
        }}
      />
      {tools.length > 1 && (open || mine.length > 0) && (
        <Lines>
          {tools.map(({ id, name, title }) => (
            <Line
              key={id}
              main={title || name}
              end={
                <Switch
                  label={`Search with ${title || name}`}
                  on={mine.includes(id)}
                  onChange={(on) => {
                    onUse(on ? [...mine, id] : mine.filter((each) => each !== id));
                  }}
                />
              }
            />
          ))}
        </Lines>
      )}
    </>
  );
}

function Picker({
  used,
  services,
  onClose,
}: {
  used: Searcher;
  services: readonly Service[];
  onClose: () => void;
}) {
  const { refused, pick, use } = useSearcher(used, onClose);
  const tools = used === "connection" ? searching(services) : [];
  return (
    <div className="picker" role="group" aria-label={TITLE}>
      {refused && <Warning>{refused}</Warning>}
      <div className="opts">
        {SEARCHERS.map((choice) => (
          <Option
            key={choice.id}
            choice={choice}
            pressed={choice.id === used}
            onPress={() => {
              pick(choice.id);
            }}
          />
        ))}
        {services.map((service) => (
          <ServiceSearch key={service.id} service={service} used={tools} onUse={use} />
        ))}
      </div>
      <div>
        <Button action="close" onClick={onClose}>
          {used === "connection" ? "Close" : "Leave it"}
        </Button>
      </div>
    </div>
  );
}

function WebSearch({ used }: { used: Searcher }) {
  const { data: services = [] } = useQuery(servicesQuery);
  const [open, setOpen] = useState(false);
  return (
    <div>
      <Line
        main={TITLE}
        note={noteOf(used, services)}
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
      {open && (
        <Picker
          used={used}
          services={services}
          onClose={() => {
            setOpen(false);
          }}
        />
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
