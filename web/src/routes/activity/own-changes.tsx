// What Jess changed by itself in its skills and scripts (jess-activity.js, "Changed how I write quotes"): why, what was and
// what is, and the page of each.

import { Link, useNavigate } from "@tanstack/react-router";

import { Button } from "@/components/button";
import type { Entry } from "@/routes/activity/data";
import { BeforeAndNow } from "@/routes/library/changed";
import { pageOf, titleOf } from "@/routes/library/data";

/** The page of the only one an entry changed, in its row of buttons. */
export function OpenChanged({ changes }: { changes: Entry["own_changes"] }) {
  const navigate = useNavigate();
  const [change, ...others] = changes;
  const [name, ...more] = change?.names ?? [];
  if (!change || !name || others.length || more.length) return null;
  return (
    <Button
      action="show"
      onClick={() => void navigate({ to: "/brain", search: { open: pageOf(change.kind, name) } })}
    >
      Open the {change.kind}
    </Button>
  );
}

export function OwnChanges({ changes }: { changes: Entry["own_changes"] }) {
  const several = changes.length > 1 || (changes[0]?.names.length ?? 0) > 1;
  return changes.map((change, i) => (
    <div key={i} className="grid gap-2">
      <p className="read">{change.why}</p>
      <BeforeAndNow change={change} />
      {several && change.names.length > 0 && (
        <p className="small muted">
          Open{" "}
          {change.names.map((name, j) => (
            <span key={name}>
              {j > 0 && ", "}
              <Link className="link" to="/brain" search={{ open: pageOf(change.kind, name) }}>
                {titleOf(name)}
              </Link>
            </span>
          ))}
        </p>
      )}
    </div>
  ));
}
