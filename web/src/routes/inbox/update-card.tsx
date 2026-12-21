// Beside the card that asks before an update installs (daily-1-items.js, "An update"; tech §1.10): what changed in
// the version waiting, and where to stop being asked.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { type Card, isUpdate } from "@/routes/inbox/data";
import { ReleaseNotes } from "@/routes/settings/release-notes";
import { updatesQuery } from "@/shell/queries";

/** The version the card asks about: its first fact's value starts with it ("0.15.0. You have 0.14.0"). */
function asksAbout(card: Card, version: string): boolean {
  if (card.payload.template !== "approve") return false;
  const value = card.payload.facts[0]?.value ?? "";
  return value === version || value.startsWith(`${version}.`) || value.startsWith(`${version} `);
}

function WhatChanged({ card }: { card: Card }) {
  const { data: updates } = useQuery(updatesQuery);
  const waiting = updates?.waiting;
  return (
    <aside className="grid content-start gap-6">
      {waiting?.notes && asksAbout(card, waiting.version) && (
        <section className="sec">
          <h3>What changed</h3>
          <ReleaseNotes text={waiting.notes} />
        </section>
      )}
      <p className="small muted">
        You asked me to ask first.{" "}
        <Link className="link" to="/settings/$page" params={{ page: "updates" }}>
          Change that
        </Link>
      </p>
    </aside>
  );
}

/** Beside the card open, when it asks about an update. */
export function UpdateAside({ card }: { card: Card }) {
  return isUpdate(card) ? <WhatChanged card={card} /> : null;
}
