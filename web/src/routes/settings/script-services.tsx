// Settings, Skills and scripts, Services scripts may use (setup-skills.js; D167): each one allowed, by you or by a key you
// saved. Taking one back names the scripts that stop before it does.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { type Service, servicesQuery, titleOf } from "@/routes/library/data";
import { secretsQuery } from "@/routes/settings/connections-data";
import { Section } from "@/routes/settings/parts";
import { useSending } from "@/routes/settings/use-sending";
import { useFocusInside } from "@/shell/focus";
import { useFormat } from "@/shell/format";
import { useWrite } from "@/shell/undo-context";

/** "Invoice check and Parcel tracker stop until you allow it again." */
function stopsText(stops: readonly string[]): string {
  const titles = stops.map(titleOf);
  const last = titles.pop();
  if (!last) return "No script needs it now.";
  if (!titles.length) return `${last} stops until you allow it again.`;
  return `${titles.join(", ")} and ${last} stop until you allow it again.`;
}

function TakeBackCard({
  service: { host, stops },
  busy,
  onTake,
  onClose,
}: {
  service: Service;
  busy: boolean;
  onTake: () => void;
  onClose: () => void;
}) {
  const form = useFocusInside();
  return (
    <form
      ref={form}
      className="card"
      aria-label={`Take back ${host}`}
      onSubmit={(event) => {
        event.preventDefault();
        onTake();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <p>{stopsText(stops)}</p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="undo" disabled={busy}>
          Take it back
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}

/** Its key allows it for as long as it is saved, so the way to take it back is to delete the key. */
function KeptByKey({ host, name }: { host: string; name: string }) {
  const format = useFormat();
  const { data: secrets = [] } = useQuery(secretsQuery);
  const key = secrets.find((each) => each.name === name && each.allowed_hosts.includes(host));
  const saved = key ? `, ${format.date(key.saved_at)}` : "";
  return (
    <Line
      wrap
      main={host}
      note={`With a key you saved${saved}. To take it back, delete the key`}
      end={
        <Link
          className="link"
          to="/settings/$page"
          params={{ page: "connections" }}
          search={key ? { open: key.id } : {}}
        >
          {name}
        </Link>
      }
    />
  );
}

function AllowedService({ service }: { service: Service }) {
  const format = useFormat();
  const write = useWrite();
  const { busy, refused, send } = useSending();
  const [asking, setAsking] = useState(false);
  const { host, allowed_at: allowedAt } = service;
  const take = async () => {
    await send(() =>
      write(
        (init) => api.POST("/api/library/services/take-back", { body: { host }, ...init }),
        () => `Scripts no longer reach ${host}`,
      ),
    );
    setAsking(false);
  };
  return (
    <div>
      <Line
        main={host}
        note={allowedAt && `Allowed on ${format.date(allowedAt)}`}
        end={
          <Button
            action="undo"
            small
            aria-label={`Take back ${host}`}
            aria-expanded={asking}
            onClick={() => {
              setAsking(!asking);
            }}
          >
            Take back
          </Button>
        }
      />
      {asking && (
        <TakeBackCard
          service={service}
          busy={busy}
          onTake={() => void take()}
          onClose={() => {
            setAsking(false);
          }}
        />
      )}
      {refused && <Warning>{refused}</Warning>}
    </div>
  );
}

export function Services() {
  const { data: services } = useQuery(servicesQuery);
  if (!services) return null;
  return (
    <Section title="Services scripts may use" sub="Scripts that read your data reach only these.">
      {services.length ? (
        <Lines>
          {services.map((service) =>
            service.key ? (
              <KeptByKey key={service.host} host={service.host} name={service.key} />
            ) : (
              <AllowedService key={service.host} service={service} />
            ),
          )}
        </Lines>
      ) : (
        <p className="muted none">None yet. I ask when a script needs one.</p>
      )}
    </Section>
  );
}
