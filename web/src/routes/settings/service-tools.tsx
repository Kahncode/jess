// The tools of an MCP server, as you accepted them (setup-connect-app.js, Pick its tools): what it may read and do, and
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

export function ServiceTools({ service, writes }: { service: Service; writes: ServiceWrites }) {
  const parts = [
    { title: "What I may read", tools: service.tools.filter(({ acts }) => !acts) },
    { title: "What I may do", tools: service.tools.filter(({ acts }) => acts) },
  ];
  return parts.map(
    ({ title, tools }) =>
      tools.length > 0 && (
        <Section key={title} title={title}>
          <Lines>
            {tools.map((tool) => (
              <ToolLine key={tool.id} tool={tool} writes={writes} />
            ))}
          </Lines>
        </Section>
      ),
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
              onChange={(next) => void writes.setCopies(next)}
            />
          }
        />
      </Lines>
    </Section>
  );
}
