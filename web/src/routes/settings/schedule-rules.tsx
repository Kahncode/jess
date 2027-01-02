// Settings, Schedule rules (setup-rules.js): your week, how full a day gets, how you get around, and every rule of the
// kinds Jess knows, whichever page set it.

import { useQuery } from "@tanstack/react-query";

import { api, dataOf } from "@/api/client";
import { Warning } from "@/components/surfaces";
import { length } from "@/routes/projects/words";
import { useRules } from "@/routes/rules/data";
import { KnownRules } from "@/routes/rules/known";
import { PaceRules } from "@/routes/rules/pace";
import { GettingAround } from "@/routes/rules/travel";
import { Section } from "@/routes/settings/parts";
import { WindowsEditor } from "@/routes/windows/editor";
import { liveQuery } from "@/shell/live";

const learnedQuery = liveQuery({
  queryKey: ["plan-learned"],
  queryFn: async () => dataOf(await api.GET("/api/plan/learned")),
  tables: ["learned_capacities", "learned_ratios", "rules"],
});

/** Your usual day, once some days told it, beside the limit it is planned within (D205). */
function usePaceText(): string {
  const { data } = useQuery(learnedQuery);
  const usual = data?.usual_day;
  if (!usual?.days) return "Where I start. Change them, or tell me when a day is different.";
  const { minutes, planned_minutes: planned } = usual;
  const upTo = planned === minutes ? "that" : length(planned);
  return `You usually finish ${length(minutes)} a day, so I plan up to ${upTo}. Urgent work may go over. Change these, or tell me when a day is different.`;
}

export function ScheduleRulesPage() {
  const rules = useRules();
  const pace = usePaceText();
  return (
    <div className="page">
      <Section
        title="Your windows"
        sub="Drag a window to move it, or its lower edge to make it longer."
      >
        <WindowsEditor />
      </Section>
      {rules.refused && <Warning>{rules.refused}</Warning>}
      <div className="two">
        <Section title="How full a day gets" sub={pace}>
          <PaceRules rules={rules} />
        </Section>
        <Section
          title="Getting around"
          sub="I add the way there and back around anything with a place. You can change one trip in the week."
        >
          <GettingAround />
        </Section>
      </div>
      <Section title="Rules" sub="Kinds I know. You set the value and how strict it is.">
        <KnownRules rules={rules} />
      </Section>
    </div>
  );
}
