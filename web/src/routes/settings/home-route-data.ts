// Going out from a computer at home (tech §5.5): what Jess says of it, giving it the key of your tailnet, its test, which
// alone turns it on, and turning it off.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, dataOf, type Schemas, send } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { handOver } from "@/lib/secure-field";
import { REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { inSentence } from "@/routes/settings/device-names";
import { liveQuery, readAgain } from "@/shell/live";

export type HomeRoute = Schemas["HomeRouteView"];
export type HomeTest = Schemas["HomeRouteTest"];

export const HOME_ROUTE = "/settings/home-route";

const JOINING_MS = 2000;
// A computer you just allowed at Tailscale shows by itself
const CHOOSING_MS = 5000;
const SETTLED_MS = 60_000;

export const homeRouteQuery = liveQuery({
  queryKey: ["home-route"],
  queryFn: async () => dataOf(await api.GET("/api/home-route")),
  // Each change has its entry in Activity
  tables: ["change_sets", "home_routes"],
});

/** Read again and again while its page is open: what Tailscale does is in no live stream. */
export function useHomeRoute(): HomeRoute | undefined {
  const { data } = useQuery({
    ...homeRouteQuery,
    refetchInterval: ({ state: { data: route } }) => {
      if (route?.joining) return JOINING_MS;
      return route?.joined && !route.turned_on ? CHOOSING_MS : SETTLED_MS;
    },
  });
  return data;
}

/** Whether its computer answers now. Off is no alert: Jess goes out from the server meanwhile. */
export const isOnText = ({ on }: HomeRoute) => (on ? "It is on" : "It is off");

export function lastUsedText({ last_used_at: at }: HomeRoute, format: Formatter): string {
  return at ? `Last used ${inSentence(format.ago(at))}` : "Not used yet";
}

const WORDS = {
  ...REFUSED,
  invalid_value: "That isn't a Tailscale key. One starts with tskey-auth-.",
};

export type Doing = "key" | "test" | "off";

/** What the page does, one thing at a time: `test` is what the last test found, until something else is done. */
export function useHomeRouteWrites() {
  const queryClient = useQueryClient();
  const [doing, setDoing] = useState<Doing | null>(null);
  const [refused, setRefused] = useState("");
  const [test, setTest] = useState<HomeTest | null>(null);
  /** Whether it went through. */
  const run = async (what: Doing, call: () => Promise<void>): Promise<boolean> => {
    if (doing) return false;
    setDoing(what);
    setRefused("");
    setTest(null);
    let went = true;
    try {
      await call();
    } catch (error) {
      went = false;
      setRefused(refusalText(error, WORDS));
    }
    await readAgain(queryClient, homeRouteQuery.queryKey);
    setDoing(null);
    return went;
  };
  return {
    doing,
    refused,
    test,
    forgetTest: () => {
      setTest(null);
    },
    giveKey: (key: string) =>
      run("key", () => handOver((init) => api.POST("/api/home-route/key/fields", init), key)),
    tryComputer: (address: string) =>
      run("test", async () => {
        const body = { address };
        setTest(await send((init) => api.POST("/api/home-route/test", { body, ...init })));
      }),
    turnOff: () =>
      run("off", async () => {
        // 204: there is no data to read
        await send(async (init) => {
          const { error, response } = await api.DELETE("/api/home-route", init);
          return { data: response.ok ? null : undefined, error, response };
        });
      }),
  };
}

export type HomeRouteWrites = ReturnType<typeof useHomeRouteWrites>;

/** The page "Set it up" opens, on the card that proposes it (jess/commands/home_route/suggesting.py). */
export function opensHomeRoute(
  card: { kind: string },
  answer: { template: string; option?: string },
): string | null {
  return card.kind === "home_route.suggest" && answer.option === "set_up" ? HOME_ROUTE : null;
}
