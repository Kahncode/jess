// Settings, Schedule rules (setup-rules.js): your week, how full a day gets, how you get around, and every rule of the
// kinds Jess knows, whichever page set it.

import { Warning } from "@/components/surfaces";
import { useRules } from "@/routes/rules/data";
import { KnownRules } from "@/routes/rules/known";
import { PaceRules } from "@/routes/rules/pace";
import { GettingAround } from "@/routes/rules/travel";
import { Section } from "@/routes/settings/parts";
import { WindowsEditor } from "@/routes/windows/editor";

export function ScheduleRulesPage() {
  const rules = useRules();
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
        <Section
          title="How full a day gets"
          sub="Where I start. Change them, or tell me when a day is different."
        >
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
