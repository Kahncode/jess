// Where others link to a person (features §16c, D146). Their page is the Brain's; someone with none yet is shown here,
// by their name and the same parts (jess-brain-2-forms.js, A person).

import { useQuery } from "@tanstack/react-query";
import { Navigate, useCanGoBack, useRouter } from "@tanstack/react-router";

import { Icon } from "@/components/icon";
import { PersonParts } from "@/routes/brain/person";
import { peopleQuery } from "./data";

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

export function PersonPage({ id }: { id: string }) {
  const { data: people, isFetching } = useQuery(peopleQuery);
  const person = people?.find((each) => each.id === id);
  // What was read before may miss them, or have their page's old name
  if (isFetching && person?.page !== null) return null;
  if (person && person.page !== null)
    return <Navigate to="/brain" search={{ open: person.page }} replace />;
  return (
    <div className="narrow">
      <div className="page">
        <div className="grid gap-2">
          <Back />
          {person && <h1>{person.name}</h1>}
          {person?.company && <p className="muted">{person.company.name}</p>}
        </div>
        {person ? (
          <PersonParts key={id} person={person} />
        ) : (
          <p className="muted">
            {people
              ? "I can't find this person. They may have been joined with another."
              : "I couldn't read who this is."}
          </p>
        )}
      </div>
    </div>
  );
}
