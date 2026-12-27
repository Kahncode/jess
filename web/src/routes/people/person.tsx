// A person's page (jess-brain-2-forms.js, A person; features §16c): what their page in the Brain says, when they can be
// reached, when you were last in touch, their addresses and the facts. Someone with no page in the Brain opens too.

import { useQuery } from "@tanstack/react-query";
import { useCanGoBack, useRouter } from "@tanstack/react-router";

import { ApiError } from "@/api/client";
import { Icon } from "@/components/icon";
import { Line, Lines } from "@/components/surfaces";
import { openText, openTimesOf } from "@/routes/projects/when/opening";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";
import { pageQuery, type Person, personQuery, usePersonWrites } from "./data";
import { History } from "./history";
import { KeepInTouch } from "./keep-in-touch";
import { Addresses, Facts } from "./known";

function Back() {
  const router = useRouter();
  if (!useCanGoBack()) return null;
  return (
    <button
      type="button"
      className="link back"
      onClick={() => {
        router.history.back();
      }}
    >
      <Icon name="left" />
      Back
    </button>
  );
}

function Reached({ person: { name, hours } }: { person: Person }) {
  const format = useFormat();
  if (!hours) return null;
  const times = openTimesOf(hours.hours).map((each) => openText(format, each));
  return (
    <Section
      title={`When ${name} can be reached`}
      about={`I plan calls and meetings with ${name} in these hours.`}
    >
      <Lines>
        <Line main={times.filter(Boolean).join(". ")} note={format.zoneName(hours.time_zone)} />
      </Lines>
    </Section>
  );
}

function Open({ person }: { person: Person }) {
  const { id, name, company, page, addresses, keep_in_touch } = person;
  const writes = usePersonWrites(id);
  const { data: brain } = useQuery({ ...pageQuery(page ?? ""), enabled: page !== null });
  return (
    <div className="page">
      <div className="grid gap-2">
        <Back />
        <h1>{name}</h1>
        {company && <p className="muted">{company.name}</p>}
        {brain?.summary && <p className="read">{brain.summary}</p>}
      </div>
      <Reached person={person} />
      <Section title="Last contact">
        <History id={id} name={name} />
        <KeepInTouch rhythm={keep_in_touch} onChoose={writes.keepInTouch} />
      </Section>
      <Section title="Addresses">
        <Addresses addresses={addresses} writes={writes} />
      </Section>
      {brain && brain.facts.length > 0 && (
        <Section title="Facts">
          <Facts path={brain.path} facts={brain.facts} writes={writes} />
        </Section>
      )}
    </div>
  );
}

export function PersonPage({ id }: { id: string }) {
  const { data: person, error } = useQuery(personQuery(id));
  if (!person && !error) return null;
  return (
    <div className="narrow">
      {person ? (
        <Open key={id} person={person} />
      ) : (
        <div className="page">
          <Back />
          <p className="muted">
            {error instanceof ApiError && error.status === 404
              ? "I can't find this person. They may have been joined with another."
              : "I couldn't read this person's page."}
          </p>
        </div>
      )}
    </div>
  );
}
