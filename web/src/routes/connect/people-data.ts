// Looking back in an account's mail for the people you know (features §14, D146): how far, and where it is.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

export type Back = Schemas["Back"];
export type LookingBack = Schemas["LookingBack"];

// While it looks back: each part of it read says so in no change of its own
const WHILE_LOOKING_MS = 5000;

export const lookingBackQuery = {
  ...liveQuery({
    queryKey: ["people", "looking-back"],
    queryFn: async () => dataOf(await api.GET("/api/people/looking-back")),
    tables: ["people_lookbacks", "connections"],
  }),
  refetchInterval: ({ state }: { state: { data?: LookingBack[] | undefined } }) =>
    state.data?.some((each) => each.state === "looking") ? WHILE_LOOKING_MS : false,
};

const REFUSED = {
  mail_off: "Mail is off in this account, so I can't look back.",
  not_found: "This account was removed already.",
};

/** Say how far back to look in this account. */
export function useLookBack(accountId: string) {
  const write = useWrite();
  const queryClient = useQueryClient();
  const [refused, setRefused] = useState("");
  // Pressed, and not read back yet
  const [asked, setAsked] = useState<Back | null>(null);
  const look = async (back: Back) => {
    setRefused("");
    setAsked(back);
    try {
      const params = { path: { connection_id: accountId } };
      await write((init) =>
        api.PUT("/api/connections/{connection_id}/people", { params, body: { back }, ...init }),
      );
      await queryClient.invalidateQueries({ queryKey: lookingBackQuery.queryKey });
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    }
    setAsked(null);
  };
  return { look, asked, refused };
}
