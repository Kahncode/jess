// A stand-in for going out from home: what Tailscale's container says, the key it was given, and what its next tests find.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

type Test = Schemas["HomeRouteTest"];

export const DESK = { address: "100.64.0.7", name: "desk-computer" };
export const LAPTOP = { address: "100.64.0.8", name: "laptop" };
export const PASSED: Test = {
  problem: null,
  home_address: "198.51.100.20",
  server_address: "203.0.113.5",
};

export interface FakeHomeRoute {
  view: Schemas["HomeRouteView"];
  tests: Test[];
  /** "METHOD /path", with its body. */
  writes: [string, unknown][];
}

export function fakeHomeRoute(view: Partial<FakeHomeRoute["view"]> = {}): FakeHomeRoute {
  return {
    view: {
      turned_on: false,
      running: false,
      joining: false,
      joined: false,
      problem: null,
      computers: [],
      computer: null,
      on: false,
      home_address: null,
      server_address: null,
      last_used_at: null,
      ...view,
    },
    tests: [],
    writes: [],
  };
}

export function homeRouteAnswers(home: FakeHomeRoute): Record<string, Answer> {
  return {
    "GET /api/home-route": () => Response.json(home.view),
    "POST /api/home-route/key/fields": () =>
      Response.json({ path: "/api/secure-fields/home", seconds: 600 }),
    "POST /api/secure-fields/home": (_, { body }) => {
      home.writes.push(["POST /api/secure-fields/home", body]);
      home.view = { ...home.view, joining: true, joined: false, problem: null };
      // Handed over, kept nowhere
      return Response.json(null);
    },
    "POST /api/home-route/test": (_, { body }) => {
      home.writes.push(["POST /api/home-route/test", body]);
      const test = home.tests.shift() ?? PASSED;
      const { address } = body as { address: string };
      const computer = home.view.computers.find((each) => each.address === address) ?? null;
      const on = test.problem === null;
      home.view = {
        ...home.view,
        turned_on: on,
        on,
        computer,
        home_address: on ? (test.home_address ?? null) : null,
        server_address: on ? (test.server_address ?? null) : null,
      };
      return Response.json(test);
    },
    "DELETE /api/home-route": () => {
      home.writes.push(["DELETE /api/home-route", null]);
      home.view = fakeHomeRoute().view;
      return new Response(null, { status: 204 });
    },
  };
}
