// The guide to go out from a computer at home (setup-home-route.js; features §18b, tech §5.5): Tailscale passes the traffic
// on, and its rules keep Jess out of your devices. Rules add up, so the one that lets everything through has to go.
// Names and addresses are those of Tailscale's documentation: Configure a device as an exit node, Grants explained, Auth keys.

import type { Schemas } from "@/api/client";
import type { Guide, GuideTest } from "@/guides/guide";

export type HomeField = "key";
export type HomeCheck = "home";
export type HomeRouteProblem = Schemas["HomeProblem"] | Schemas["JoinProblem"];
export type HomeRouteGuide = Guide<HomeField, HomeCheck, HomeRouteProblem> & {
  test: GuideTest<HomeCheck, HomeRouteProblem>;
};

const CONSOLE = "https://console.tailscale.com/admin";
const MACHINES = { text: "Machines", href: `${CONSOLE}/machines` };
const RULES = { text: "Access controls", href: `${CONSOLE}/acls` };
const KEYS = { text: "Keys", href: `${CONSOLE}/settings/keys` };
const ON_LINUX = {
  text: "two commands",
  href: "https://tailscale.com/docs/features/exit-nodes/configure",
};

const POLICY = `"tagOwners": {
  "tag:jess-exit": ["autogroup:admin"],
},
"grants": [
  {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
  {"src": ["tag:jess-exit"], "dst": ["autogroup:internet"], "ip": ["*"]},
],`;

const PROBLEMS: HomeRouteGuide["test"]["problems"] = {
  not_joined: {
    text: "I'm not in your tailnet any more",
    note: "Make a new key and give it to me in step 2.",
    step: 2,
  },
  key_refused: {
    text: "Tailscale refused this key",
    note: "A key works once, and not for ever. Make a new one in step 2.",
    step: 2,
  },
  key_untagged: {
    text: "This key has no tag, so I left at once",
    note: "Without the tag I could reach your devices. Make a new key in step 2, with the tag jess-exit.",
    step: 2,
  },
  not_started: {
    text: "I couldn't start what joins your tailnet",
    note: "The server may be busy with an update, or can't download Tailscale. I deleted the key. Wait a few minutes, then give me one again in step 2.",
    step: 2,
  },
  computer_off: {
    text: "That computer doesn't answer",
    note: "Turn it on, or choose another one in step 3.",
    step: 3,
  },
  no_answer: {
    text: "That computer answers, but nothing comes back through it",
    note: "Check that it runs as an exit node and is allowed to, in step 1. Then check that both rules of step 2 are saved.",
    step: 1,
  },
  same_address: {
    text: "Sites still see the server's address",
    note: "That computer goes out from the same place as the server. Choose one at home in step 3.",
    step: 3,
  },
  tailnet_reached: {
    text: "I can still reach your devices",
    note: 'A rule is still too wide, so I stay on the server. In step 2, look for one that starts from "*", change it to "autogroup:member", and save.',
    step: 2,
  },
};

/** `seen`: the addresses sites saw in the last test, from home and from the server. */
export function homeRouteGuide(
  seen: { home: string; server: string | null } | null = null,
): HomeRouteGuide {
  return {
    id: "home-route",
    name: "Browse from home",
    steps: [
      {
        title: "Let your computer pass my traffic on",
        line: [
          'In Tailscale on that computer, choose "Exit node", then "Run exit node". On Linux, it takes ',
          ON_LINUX,
          ". Then find it in ",
          MACHINES,
          ', choose "Edit exit node" in its menu, and tick "Allow exit node routing".',
        ],
      },
      {
        title: "Give me a rule and a key",
        line: [
          "In ",
          RULES,
          ', JSON editor, put these lines in place of "grants", or of "acls" if you have that instead, then save. Keep any other tag or rule you wrote, but none that starts from "*": rules add up, so that one would let me reach your devices.',
        ],
        copy: [{ value: POLICY }],
        then: [
          "Your own devices still reach everything, this server too. A device with a tag can be reached, but reaches nothing until a rule names it. Then, in ",
          KEYS,
          ', choose "Generate auth key": leave Reusable off, turn on Pre-approved and Tags, and pick tag:jess-exit.',
        ],
        fields: [
          {
            id: "key",
            label: "Tailscale key",
            secret: true,
            hint: "Used once, to join your tailnet, and kept nowhere. I never see it.",
            pattern: {
              source: "\\s*tskey-auth-\\S+\\s*",
              words: "A Tailscale key starts with tskey-auth-",
            },
          },
        ],
      },
      { title: "Choose the computer" },
    ],
    test: {
      button: "Test it",
      checks: {
        home: {
          text: seen ? `Sites see ${seen.home}, your home's` : "I go out from your home",
          ...(seen?.server && { note: `The server's is ${seen.server}` }),
        },
      },
      problems: PROBLEMS,
    },
  };
}
