// The tools of a service, as you accepted them (setup-connect-app.js, Pick its tools): what it may read and do, and
// what it says otherwise now, which waits for your yes.

import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { Section } from "@/routes/settings/section";
import type { Service, Tool } from "@/routes/settings/services-data";
import type { ServiceWrites } from "@/routes/settings/use-service";

const STATE: Partial<Record<Tool["state"], string>> = {
  changed: "It changed since you said yes, so I don't use it",
  new: "New, so I don't use it yet",
  gone: "The service no longer has it",
};

function ToolLine({ tool, writes }: { tool: Tool; writes: ServiceWrites }) {
  const { offered, state, acts, on } = tool;
  const name = tool.title || tool.name;
  const note = STATE[state] ?? (acts ? "Asks each time" : undefined);
  return (
    <Line
      main={name}
      note={note}
      end={
        offered ? (
          <Button
            action="confirm"
            small
            aria-label={`Allow ${name}`}
            onClick={() => void writes.acceptTool(tool, offered)}
          >
            Allow
          </Button>
        ) : (
          state !== "gone" && (
            <Switch label={name} on={on} onChange={(next) => void writes.pick(tool, next)} />
          )
        )
      }
    />
  );
}

interface Part {
  service: Service;
  writes: ServiceWrites;
}

function Tools({
  writes,
  title,
  about,
  tools,
}: Pick<Part, "writes"> & Record<"title" | "about", string> & { tools: Tool[] }) {
  if (!tools.length) return null;
  return (
    <Section title={title} about={about}>
      <Lines>
        {tools.map((tool) => (
          <ToolLine key={tool.id} tool={tool} writes={writes} />
        ))}
      </Lines>
    </Section>
  );
}

export function MayRead(part: Part) {
  const tools = part.service.tools.filter(({ acts }) => !acts);
  return (
    <Tools writes={part.writes} title="What I may read" about="On from the start." tools={tools} />
  );
}

export function MayDo(part: Part) {
  const { name, tools } = part.service;
  return (
    <Tools
      writes={part.writes}
      title="What I may do"
      about={`From ${name}'s own list. If it changes, I ask before I use what is new.`}
      tools={tools.filter(({ acts }) => acts)}
    />
  );
}

/** What I go through in it, such as the notes of a meeting: copied, or only linked. */
export function ServiceCopies({ service, writes }: { service: Service; writes: ServiceWrites }) {
  return (
    <Section title="What I go through in it">
      <Lines>
        <Line
          main="Keep a copy"
          note={
            service.links_only
              ? "I keep a link and short excerpts, and read it there again"
              : "It stays here, even when the service deletes it"
          }
          end={
            <Switch
              label="Keep a copy"
              on={!service.links_only}
              onChange={(next) => void writes.change({ links_only: !next })}
            />
          }
        />
      </Lines>
    </Section>
  );
}
