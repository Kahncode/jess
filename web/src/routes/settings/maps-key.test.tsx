import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { MAPS_SETUP } from "@/routes/settings/connections-data";
import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";
import { secret } from "@/test/fake-settings";

const KEY = "maps-typed-7c2e";
const SAVED = { ...secret("m", "Google Maps key"), kind: "maps_key" as const };

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** The setup, with what Google answers each key in turn: null when all works. */
function setUp(...answers: (Schemas["MapsKeyTest"] | null)[]) {
  let secrets: Schemas["SecretView"][] = [];
  const posted: unknown[] = [];
  serve({
    "GET /api/session": () => Response.json({ id: "s1" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, locale: navigator.language }),
    "GET /api/vault": () => Response.json({ state: "open" }),
    "GET /api/mcp/servers": () => Response.json([]),
    "GET /api/secrets": () => Response.json(secrets),
    "GET /api/agents": () => Response.json([]),
    "GET /api/connections": () => Response.json([]),
    "POST /api/places/maps-key/fields": () =>
      Response.json({ path: "/api/secure-fields/once", seconds: 600 }),
    "POST /api/secure-fields/once": (_, { body }) => {
      posted.push(body);
      const test = answers.shift();
      if (test) return Response.json({ error: "maps_key_refused", test }, { status: 422 });
      secrets = [SAVED];
      return Response.json(SAVED);
    },
  });
  return { posted, ...renderAt(MAPS_SETUP) };
}

async function check() {
  fireEvent.change(await screen.findByLabelText("Key"), { target: { value: KEY } });
  fireEvent.click(screen.getByRole("button", { name: "Check the key" }));
}

/** What is under this title, once it shows. */
async function section(name: string): Promise<HTMLElement> {
  const found = (await screen.findByRole("heading", { name })).closest("section");
  if (!found) throw new Error(`${name} heads no section`);
  return found;
}

const only = (one: Partial<Schemas["MapsKeyTest"]>) => ({
  places: null,
  routes: null,
  project: "42",
  ...one,
});

it.each([
  [only({ places: "places_off" }), "Places is off", "places.googleapis.com/overview?project=42"],
  [only({ routes: "routes_off" }), "Routes is off", "routes.googleapis.com/overview?project=42"],
  [
    only({ places: "no_billing", routes: "no_billing" }),
    "The project of this key has no payment card",
    "/billing/linkedaccount?project=42",
  ],
  [
    only({ places: "wrong_key", routes: "wrong_key" }),
    "Google doesn't know this key",
    "/apis/credentials?project=42",
  ],
])("names what is missing, once, with where to fix it: %o", async (test, words, address) => {
  setUp(test);
  await check();

  const missing = await section("Something is missing");
  expect(within(missing).getAllByText(words, { exact: false })).toHaveLength(1);
  const links = within(missing).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href")).join(" ")).toContain(address);
});

it("saves a key that works after one that didn't, and keeps it nowhere on the page", async () => {
  const { posted, router, queryClient } = setUp(only({ places: "places_off" }), null);
  await check();
  await section("Something is missing");
  await check();

  const works = await section("It works");
  expect(works).toHaveTextContent("I can look places up");
  expect(posted).toEqual([KEY, KEY]);
  const cached = queryClient.getQueryCache().getAll();
  expect(JSON.stringify(cached.map((query) => query.state.data))).not.toContain(KEY);
  expect(document.documentElement.outerHTML).not.toContain(KEY);

  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  await waitFor(() => {
    expect(router.state.location.href).toBe("/settings/connections?open=m");
  });
  expect(await screen.findByRole("region", { name: "Google Maps key" })).toBeInTheDocument();
});
