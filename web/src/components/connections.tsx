import { Button } from "@/components/button";
import { Dot } from "@/components/surfaces";

export interface Connection {
  id: string;
  name: string;
  /** Working, or failed: a failure says what it stops. */
  health: { ok: true; seen: string } | { ok: false; why: string };
}

/** One connection: its health as a dot with its words, and Reconnect when it failed. No pencil on a failure. */
export function ConnectionRow({
  connection,
  onReconnect,
}: {
  connection: Connection;
  onReconnect: (id: string) => void;
}) {
  const { health } = connection;
  return (
    <div
      className="connection flex items-center gap-2"
      data-state={health.ok ? "working" : "failed"}
    >
      <Dot status={health.ok ? "done" : "failed"} />
      <span className="min-w-0 flex-1">
        {connection.name}
        {!health.ok && (
          <>
            <br />
            <span className="small muted">{health.why}</span>
          </>
        )}
      </span>
      {health.ok ? (
        <span className="small muted">{health.seen}</span>
      ) : (
        <Button
          action="connect"
          small
          onClick={() => {
            onReconnect(connection.id);
          }}
          aria-label={`Reconnect ${connection.name}`}
        >
          Reconnect
        </Button>
      )}
    </div>
  );
}
