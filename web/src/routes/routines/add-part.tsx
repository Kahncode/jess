// Adding a part (jess-automations.js, "A routine of yours"): something Jess does already, a skill or a script picked from
// those there are, or in your words.

import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import type { Known } from "./known-parts";
import { useSending } from "./use-sending";
import type { PartWriting } from "./use-writing";

export function AddPart({ writing }: { writing: PartWriting }) {
  return (
    <section className="card" aria-label="Add a part" data-add-part>
      <h3>Add a part</h3>
      <div className="flex flex-wrap gap-2">
        <Button
          action="add"
          autoFocus={writing.wrote}
          onClick={() => {
            writing.choose("built_in");
          }}
        >
          Something I already do
        </Button>
        <Button
          action="add"
          onClick={() => {
            writing.choose("library");
          }}
        >
          A skill or a script
        </Button>
        <Button action="edit" onClick={writing.inYourWords}>
          In your words
        </Button>
      </div>
    </section>
  );
}

function Row({ one, first, onPick }: { one: Known; first: boolean; onPick: () => void }) {
  const { missing } = one.fields;
  const said = (
    <>
      {one.name}
      {one.about && <span className="small muted block">{one.about}</span>}
    </>
  );
  if (missing.length)
    return (
      <Line
        main={said}
        note={`Ask me in a chat to add it: it needs what can't be typed here (${missing.join(", ")}).`}
      />
    );
  return (
    <button type="button" className="line link-line" autoFocus={first} onClick={onPick}>
      <span>{said}</span>
    </button>
  );
}

const LIBRARY = [
  { type: "skill", title: "Skills" },
  { type: "script", title: "Scripts" },
] as const;

/** Those there are, to pick one. */
export function PickPart({
  step,
  known,
  writing,
}: {
  step: "built_in" | "library";
  known: readonly Known[];
  writing: PartWriting;
}) {
  const { refused, send } = useSending();
  const title = step === "built_in" ? "Something I already do" : "A skill or a script";
  const groups =
    step === "built_in"
      ? [{ title: "", parts: known.filter(({ type }) => type === "built_in") }]
      : LIBRARY.map(({ type, title: name }) => ({
          title: name,
          parts: known.filter((each) => each.type === type),
        }));
  const shown = groups.filter(({ parts }) => parts.length);
  const first = shown[0]?.parts.find(({ fields }) => !fields.missing.length);
  return (
    <section className="card" aria-label={title}>
      <h3>{title}</h3>
      {shown.map(({ title: name, parts }) => (
        <div key={name} role="group" aria-label={name || title}>
          {name && <span className="label">{name}</span>}
          <Lines>
            {parts.map((one) => (
              <Row
                key={one.key}
                one={one}
                first={one === first}
                onPick={() => void send(() => writing.pick(one))}
              />
            ))}
          </Lines>
        </div>
      ))}
      {!shown.length && (
        <p className="muted">There is none yet. Say what you want in your words instead.</p>
      )}
      {refused && <Warning>{refused}</Warning>}
      <div>
        <Button action="close" autoFocus={!first} onClick={writing.leave}>
          Leave it
        </Button>
      </div>
    </section>
  );
}
