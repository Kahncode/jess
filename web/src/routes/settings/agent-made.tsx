// The key of another agent, just made (setup-agents.js, An agent's key): shown once, from the state of what made it, and
// nowhere else. Leaving forgets it.

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { configOf, type ShownKey } from "@/routes/settings/agents-data";

export function MadePane({ made, onDone }: { made: ShownKey; onDone: () => void }) {
  const title = `${made.key.name} can come in`;
  return (
    <section className="page confirm" aria-label={title}>
      <div role="status">
        <h2>{title}</h2>
        <p className="muted">Copy this now. The key is not shown again.</p>
      </div>
      <Command>{configOf(made)}</Command>
      <div className="grid gap-2">
        <p>
          Add it to the agent&apos;s MCP servers. For a script, this is the address, with the same
          key:
        </p>
        <Command>{made.api_address}</Command>
      </div>
      <p className="small muted">It works only on devices in your tailnet.</p>
      <div>
        <Button action="confirm" variant="primary" onClick={onDone}>
          Done
        </Button>
      </div>
    </section>
  );
}
