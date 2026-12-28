// Beside the interview about how you write: what it has for each part, from emails you sent and from your answers.

import { Link } from "@tanstack/react-router";

import type { Schemas } from "@/api/client";
import { HOW_YOU_WRITE } from "./data";
import type { InterviewChat } from "./interview-chat";

function Gathered({ part: { seen, said } }: { part: Schemas["PartSoFar"] }) {
  if (!seen && !said.length) return <span className="muted">Not asked yet</span>;
  return (
    <div className="grid gap-2">
      {seen && <p className="whitespace-pre-line">{seen}</p>}
      {said.map(({ question, answer }, i) => (
        <p key={i}>
          <span className="small muted">{question}</span>
          <br />
          {answer}
        </p>
      ))}
    </div>
  );
}

export function SoFar({ interview: { state, soFar } }: { interview: InterviewChat }) {
  const page = (
    <Link className="link" to="/settings/$page" params={{ page: HOW_YOU_WRITE }}>
      How you write
    </Link>
  );
  return (
    <>
      {soFar && (
        <section className="sec">
          <h3>So far</h3>
          <dl className="facts">
            {soFar.parts.map((part) => (
              <div key={part.name} className="contents">
                <dt>{part.name}</dt>
                <dd>
                  <Gathered part={part} />
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      <p className="small muted">
        {state === "done" ? (
          <>What you said yes to is on {page}.</>
        ) : (
          <>I add nothing to {page} until you say so at the end.</>
        )}
      </p>
    </>
  );
}
