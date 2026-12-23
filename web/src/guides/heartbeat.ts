// The outside heartbeat's guide (tech §1.15): two checks at healthchecks.io, whose silence emails you, and their addresses.
// Jess pings any service that takes a request at an address; only these words name one.

import type { Schemas } from "@/api/client";
import type { Guide, GuideTest } from "@/guides/guide";

export type HeartbeatField = "alive" | "backups";
type Check = keyof Schemas["HeartbeatTest"];
export type HeartbeatProblem =
  `${"alive" | "backups"}_${Exclude<Schemas["PingProblem"], "same">}` | "same";
export type HeartbeatGuide = Guide<HeartbeatField, Check, HeartbeatProblem> & {
  test: GuideTest<Check, HeartbeatProblem>;
};

interface Times {
  /** Minutes between two signs. */
  period: number;
  /** Minutes one may be late before the service alerts you: a single missed sign doesn't. */
  grace: number;
}

/** How often each sign goes out, with backups copied every so many minutes. */
export function signTimes(offSiteMinutes: number): Record<Check, Times> {
  return {
    alive: { period: 5, grace: 10 },
    backups: { period: offSiteMinutes, grace: offSiteMinutes + 30 },
  };
}

const timesText = ({ period, grace }: Times) =>
  `Set its period to ${String(period)} minutes and its grace time to ${String(grace)} minutes.`;

const ADDRESS = {
  placeholder: "https://hc-ping.com/...",
  secret: true,
  pattern: { source: "\\s*https://\\S+\\s*", words: "The whole address, starting with https://" },
} as const;

const TEST: GuideTest<Check, HeartbeatProblem> = {
  button: "Send a test sign to each",
  checks: {
    alive: { text: "The first sign arrived" },
    backups: { text: "The second sign arrived" },
  },
  problems: {
    alive_no_answer: {
      text: "The first address doesn't answer",
      note: "Check it in step 3, then test again.",
      step: 3,
    },
    alive_no_check: {
      text: "No check has the first address",
      note: "Copy it again from the check of step 1, then test again.",
      step: 1,
    },
    backups_no_answer: {
      text: "The second address doesn't answer",
      note: "Check it in step 3, then test again.",
      step: 3,
    },
    backups_no_check: {
      text: "No check has the second address",
      note: "Copy it again from the check of step 2, then test again.",
      step: 2,
    },
    same: {
      text: "Both addresses are the same",
      note: "Each sign needs its own check. Copy the second address from the one of step 2.",
      step: 2,
    },
  },
};

export function heartbeatGuide(offSiteMinutes: number): HeartbeatGuide {
  const times = signTimes(offSiteMinutes);
  return {
    id: "heartbeat",
    name: "healthchecks.io",
    steps: [
      {
        title: "Make a check that I am running",
        line: [
          "Make it in ",
          { text: "healthchecks.io", href: "https://healthchecks.io/" },
          `. ${timesText(times.alive)} Have it alert you where you look when I am down, such as your email.`,
        ],
      },
      {
        title: "Make a second check, for your backups",
        line: [`Make it beside the first. ${timesText(times.backups)}`],
      },
      {
        title: "Bring their addresses here",
        line: ["Each check shows its own ping address."],
        fields: [
          { id: "alive", label: "Address of the first check", ...ADDRESS },
          { id: "backups", label: "Address of the second check", ...ADDRESS },
        ],
      },
    ],
    test: TEST,
  };
}
