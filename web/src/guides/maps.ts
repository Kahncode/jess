// The Google Maps key's guide (setup-0-google.js; tech §5.1): a key from a Google project with billing on, tested with one
// request to each API. Each address is one Google's documentation gives, in the key's own project once a refusal named it.

import type { Schemas } from "@/api/client";
import { switchOn } from "@/guides/google";
import type { Guide, GuideTest } from "@/guides/guide";

export type MapsField = "key";
export type MapsCheck = "places" | "routes";
type Problem = Schemas["MapsProblem"];
export type MapsGuide = Guide<MapsField, MapsCheck, Problem> & {
  test: GuideTest<MapsCheck, Problem>;
};

const CONSOLE = "https://console.cloud.google.com";

/** `project`: the number of the key's project, once Google named it. */
export function mapsGuide(project: string | null): MapsGuide {
  const inProject = project ? `?project=${project}` : "";
  const places = { text: "Places", href: switchOn("places.googleapis.com", project) };
  const routes = { text: "Routes", href: switchOn("routes.googleapis.com", project) };
  const credentials = { text: "Credentials", href: `${CONSOLE}/apis/credentials${inProject}` };
  const billing = { text: "Billing", href: `${CONSOLE}/billing/linkedaccount${inProject}` };
  const wait = ", then check the key again. Google can take a few minutes.";
  return {
    id: "maps",
    name: "Google Maps",
    steps: [
      {
        title: "Make a key at Google",
        line: [
          "Turn on ",
          places,
          " and ",
          routes,
          ", then make a key in ",
          credentials,
          ". Google asks for a payment card, and charges only above a free amount each month.",
        ],
      },
      { title: "Bring it here", fields: [{ id: "key", label: "Key", secret: true }] },
    ],
    test: {
      button: "Check the key",
      checks: {
        places: { text: "I can look places up" },
        routes: { text: "I can ask for routes" },
      },
      problems: {
        places_off: { text: "Places is off", note: ["Turn on ", places, wait], step: 1 },
        routes_off: { text: "Routes is off", note: ["Turn on ", routes, wait], step: 1 },
        no_billing: {
          text: "The project of this key has no payment card",
          note: ["Add one in ", billing, wait],
          step: 1,
        },
        key_limited: {
          text: "This key isn't allowed to do that",
          note: [
            "In ",
            credentials,
            ", let it use Places and Routes, from any website or address",
            wait,
          ],
          step: 1,
        },
        wrong_key: {
          text: "Google doesn't know this key",
          note: ["Copy it again from ", credentials, ", then check it again."],
          step: 2,
        },
        no_answer: {
          text: "Google didn't answer as it should",
          note: "Wait a minute, then check the key of step 2 again.",
          step: 2,
        },
      },
    },
  };
}
