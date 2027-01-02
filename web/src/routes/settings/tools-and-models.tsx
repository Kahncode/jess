// Settings, Tools and models (setup-notices.js; features §21, tech §4.3): the two models, brain search's, speech's, reading aloud's and the
// one of each job, each with its price, what searches the web, what the month cost, its limit, and the limits by space and project.

import { useQuery } from "@tanstack/react-query";
import { Link, useRouter } from "@tanstack/react-router";
import type { ReactNode } from "react";

import { Button } from "@/components/button";
import { Line, Lines, Meter } from "@/components/surfaces";
import {
  breakdownQuery,
  COSTS,
  type Limit,
  limitOn,
  limitsQuery,
  meterQuery,
  shareOf,
  type Target,
} from "@/routes/costs/data";
import { LimitField } from "@/routes/costs/limit-field";
import { LIMIT_REACHED } from "@/routes/costs/words";
import { BrainSearch } from "@/routes/models/brain-search";
import { ReadingAloud } from "@/routes/models/reading-aloud";
import {
  atOpenRouter,
  type Choices,
  choicesQuery,
  idOf,
  type JobModel,
  type Picked,
  useModelWrites,
} from "@/routes/models/data";
import { ModelLine } from "@/routes/models/picker";
import { TwoModels } from "@/routes/models/two-models";
import { JOBS, needsTools, SLOTS } from "@/routes/models/words";
import { Section } from "@/routes/settings/section";
import { Tools } from "@/routes/settings/web-search";
import { stepAddress } from "@/routes/setup/data";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

const HERE = "/settings/tools-and-models";

/** What turns speech into text: a kind of its own, the cheapest unless you pick another. */
function Speech({
  job,
  choices,
  cost,
}: {
  job: JobModel;
  choices: Choices;
  cost: (model: Picked) => ReactNode;
}) {
  const { setJob } = useModelWrites();
  const own = job.own[0];
  const model = own ?? (choices.cheapest_speech ? atOpenRouter(choices.cheapest_speech) : null);
  if (!model) return null;
  return (
    <ModelLine
      title={JOBS[job.role]}
      model={model}
      kind="speech"
      cost={cost(model)}
      onPick={(picked) => setJob(job.role, picked)}
      reset={
        own ? { label: "Back to the cheapest", onReset: () => setJob(job.role, null) } : undefined
      }
    />
  );
}

function Job({ job, choices }: { job: JobModel; choices: Choices }) {
  const { setJob } = useModelWrites();
  if (job.follows === "cheapest_speech" || job.follows === null) return null;
  const own = job.own[0];
  const followed = SLOTS[job.follows].title.toLowerCase();
  return (
    <ModelLine
      title={JOBS[job.role]}
      does={own ? "Its own" : `The ${followed}`}
      model={own ?? choices[job.follows][0] ?? null}
      tools={needsTools(job.role)}
      onPick={(model) => setJob(job.role, model)}
      reset={
        own
          ? { label: `Back to the ${followed}`, onReset: () => setJob(job.role, null) }
          : undefined
      }
    />
  );
}

function SetUp() {
  const router = useRouter();
  return (
    <Section title="Models" about="I have none yet, so I can't talk, or sort what you tell me.">
      <div>
        <Button
          action="connect"
          variant="primary"
          onClick={() => void router.navigate({ href: stepAddress("models", HERE) })}
        >
          Set up models
        </Button>
      </div>
    </Section>
  );
}

function Models() {
  const format = useFormat();
  const { data: choices } = useQuery(choicesQuery);
  const { data: spent } = useQuery(breakdownQuery);
  if (!choices) return null;
  if (!choices.main.length && !choices.cheap.length) return <SetUp />;
  const speech = choices.roles.find(({ role }) => role === "speech_to_text");
  const costOf = (model: Picked) => {
    // OpenRouter's are there by their name alone
    const key = model.place === "openrouter" ? model.model : idOf(model);
    const cost = spent?.by_model.find((line) => line.key === key)?.cost ?? 0;
    return spent && <span className="num muted">{format.dollars(cost)} this month</span>;
  };
  return (
    <Section
      title="Models"
      about="Everything I do uses the main or the cheap one, unless you give it its own. Brain search, speech and reading aloud need their own kind. I took the cheapest for speech."
    >
      <Lines>
        <TwoModels choices={choices} cost={costOf} />
        <BrainSearch choices={choices} cost={costOf} />
        {speech && <Speech job={speech} choices={choices} cost={costOf} />}
        <ReadingAloud choices={choices} cost={costOf} />
      </Lines>
      <details>
        <summary>Models by use</summary>
        <div className="mt-2">
          <Lines>
            {choices.roles.map((job) => (
              <Job key={job.role} job={job} choices={choices} />
            ))}
          </Lines>
        </div>
      </details>
    </Section>
  );
}

function ThisMonth() {
  const format = useFormat();
  const { data: meter } = useQuery(meterQuery);
  if (!meter) return null;
  const reached = meter.level === "reached";
  return (
    <Section
      title="Model and search costs"
      about="I warn you at 80%. At the limit, what I do by myself stops; I still answer what you type."
    >
      <Meter
        label="This month"
        value={`${format.dollars(meter.used)} of ${format.dollars(meter.limit)}`}
        share={shareOf(meter.used, meter.limit)}
        reached={reached}
        note={reached ? LIMIT_REACHED : undefined}
      />
      <div>
        <Link className="link" to={COSTS}>
          See model and search costs
        </Link>
      </div>
      <LimitField
        target={{}}
        name="everything"
        label="Most per month, in dollars"
        amount={meter.limit}
      />
    </Section>
  );
}

interface LimitRow {
  key: string;
  name: string;
  target: Target;
  used: number;
}

/** Every space, then the projects and automations that have a limit. */
function useLimitRows(limits: readonly Limit[]): LimitRow[] {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const { data: spent } = useQuery(breakdownQuery);
  const costOf = (id: string) => spent?.by_space.find((line) => line.key === id)?.cost ?? 0;
  const others = limits.filter(({ target }) => target.project_id ?? target.routine);
  return [
    ...spaces.map(({ id, name }) => ({
      key: id,
      name,
      target: { space_id: id },
      used: costOf(id),
    })),
    ...others.map(({ target, name, used }) => ({
      key: target.project_id ?? target.routine ?? "",
      name: name.slice(0, 1).toUpperCase() + name.slice(1),
      target,
      used,
    })),
  ];
}

function Limits() {
  const format = useFormat();
  const { data: limits = [] } = useQuery(limitsQuery);
  const rows = useLimitRows(limits);
  if (!rows.length) return null;
  return (
    <Section
      title="Cost limits by space and project"
      about="Optional, for each month. A project or an automation sets its own on its page; anything without one counts against the month."
    >
      <Lines>
        {rows.map(({ key, name, target, used }) => (
          <Line
            key={key}
            main={name}
            end={
              <>
                <span className="num muted">{format.dollars(used)}</span>
                <LimitField target={target} name={name} amount={limitOn(limits, target)} />
              </>
            }
          />
        ))}
      </Lines>
    </Section>
  );
}

export function ToolsAndModels() {
  return (
    <div className="two">
      <div className="page">
        <Models />
        <Tools />
      </div>
      <div className="page">
        <ThisMonth />
        <Limits />
      </div>
    </div>
  );
}
