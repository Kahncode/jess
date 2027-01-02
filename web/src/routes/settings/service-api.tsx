// What an API offers, before your yes (tech §5.8): the hosts it is called at, and each of its operations. Its key is asked
// for only after.

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Line, Lines } from "@/components/surfaces";
import type { Schemas } from "@/api/client";
import { OutsideLink } from "@/components/outside-link";
import { bare } from "@/routes/settings/found-data";
import { Section } from "@/routes/settings/section";
import type { ApiService } from "@/routes/settings/services-data";
import type { ServiceWrites } from "@/routes/settings/use-service";

type Offered = Schemas["OfferedApi"];

/** What to look at before the yes, of one of its hosts. */
function hostNote({ domain, is_new, same_site }: Offered["hosts"][number]): string | undefined {
  if (is_new) return `${domain ?? "Its domain"} is less than 30 days old. Look twice`;
  if (same_site === false) return "Another site than the one that describes it";
  return is_new === null ? "I couldn't check how old it is" : undefined;
}

function Hosts({ hosts }: Pick<Offered, "hosts">) {
  return (
    <Section title="What I would reach" about="Its key goes to these, and nowhere else.">
      <Lines>
        {hosts.map((each) => {
          const note = hostNote(each);
          return (
            <Line
              key={each.host}
              main={each.host}
              note={note}
              end={note ? <Icon name="warn" /> : undefined}
            />
          );
        })}
      </Lines>
    </Section>
  );
}

function Operations({ title, operations }: { title: string; operations: Offered["operations"] }) {
  if (!operations.length) return null;
  return (
    <Section title={title}>
      <Lines>
        {operations.map(({ name, title: said, route }) => (
          <Line key={name} main={said || name} note={route} />
        ))}
      </Lines>
    </Section>
  );
}

export function ApiOffer({ service, writes }: { service: ApiService; writes: ServiceWrites }) {
  const { offered, state } = service.api;
  if (!offered || state !== "offered") return null;
  const { digest, hosts, left_out, operations, pages } = offered;
  return (
    <>
      <Hosts hosts={hosts} />
      <Operations title="What I could read" operations={operations.filter(({ acts }) => !acts)} />
      <Operations
        title="What I could do, asking each time"
        operations={operations.filter(({ acts }) => acts)}
      />
      {left_out > 0 && (
        <p className="small muted">{`I left out ${String(left_out)} that I can't use.`}</p>
      )}
      {pages && (
        <p className="small muted">
          I wrote this list from its documentation:{" "}
          {pages.map((page, i) => (
            <span key={page}>
              {i > 0 && ", "}
              <OutsideLink href={page} plain>
                {bare(page)}
              </OutsideLink>
            </span>
          ))}
        </p>
      )}
      <div>
        <Button
          action="confirm"
          variant={hosts.some(hostNote) ? undefined : "primary"}
          disabled={writes.busy !== null}
          onClick={() => void writes.acceptApi(digest)}
        >
          {`Use ${service.name}`}
        </Button>
      </div>
    </>
  );
}
