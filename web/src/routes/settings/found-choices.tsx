// What you choose about a connection (setup-connect-app.js, What I found): its space, and who writes in it.

import { useQuery } from "@tanstack/react-query";

import { Option } from "@/components/decision";
import { Segmented } from "@/components/segmented";
import { spacesQuery } from "@/shell/queries";

export function SpaceChoice({
  space,
  onChange,
}: {
  space: string | undefined;
  onChange: (id: string) => void;
}) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  return (
    <section className="sec">
      <span className="label">Space</span>
      <div>
        <Segmented
          label="Space"
          segments={spaces.map(({ id, name }) => ({ id, label: name }))}
          value={space ?? null}
          onChange={onChange}
        />
      </div>
    </section>
  );
}

const WRITERS = [
  {
    id: "others",
    label: "Other people too",
    line: "What I read there never acts without your yes",
  },
  { id: "you", label: "Only me", line: "I treat it as your own words" },
];

export function WhoWrites({
  onlyYou,
  onChange,
}: {
  onlyYou: boolean;
  onChange: (onlyYou: boolean) => void;
}) {
  return (
    <section className="sec">
      <span className="label">Who writes in it?</span>
      <div className="opts" role="group" aria-label="Who writes in it?">
        {WRITERS.map((choice) => {
          const pressed = (choice.id === "you") === onlyYou;
          return (
            <Option
              key={choice.id}
              choice={choice}
              pressed={pressed}
              onPress={() => {
                if (!pressed) onChange(!onlyYou);
              }}
            />
          );
        })}
      </div>
    </section>
  );
}
