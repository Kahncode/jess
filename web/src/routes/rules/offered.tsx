// The schedule rule a line of How to work with me would be, in the words of Schedule rules: what a yes makes.

import { useQuery } from "@tanstack/react-query";

import type { Schemas } from "@/api/client";
import { capital, subjectOf, wordsOf } from "@/routes/rules/words";
import { windowsQuery } from "@/routes/windows/data";
import { useFormat } from "@/shell/format";

export function OfferedRule({ beside }: { beside: Schemas["RuleBeside"] }) {
  const format = useFormat();
  const { data: windows = [] } = useQuery(windowsQuery);
  const { parameters, instead_of: before } = beside;
  const subject = subjectOf(beside);
  const said = (rule: typeof parameters) => {
    const { says, value, note } = wordsOf(format, rule, windows, subject === null);
    return capital([`${says} ${value}`, note].filter(Boolean).join(", "));
  };
  return (
    <dl className="facts">
      <dt>The rule</dt>
      <dd>{said(parameters)}</dd>
      <dt>For</dt>
      <dd>{subject ?? "Everything"}</dd>
      {before && (
        <>
          <dt>In place of</dt>
          <dd>{said(before)}</dd>
        </>
      )}
    </dl>
  );
}
