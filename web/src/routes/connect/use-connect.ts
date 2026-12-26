// Connecting an account, up to its provider's page: the account is added first, so whatever stops after that is kept.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send, type Schemas } from "@/api/client";
import type { GoogleKind } from "@/guides/google";
import { leaveFor } from "@/lib/leaving";
import { saveValue } from "@/lib/secure-field";
import {
  type Connection,
  connectionsQuery,
  connectRefusal,
  type SpaceChoice,
} from "@/routes/connect/data";
import { spacesQuery } from "@/shell/queries";

const at = (id: string) => ({ params: { path: { connection_id: id } } });

export interface Wanted {
  kind: GoogleKind;
  space: SpaceChoice;
  /** What was typed; null when the codes saved already stay. */
  codes: { clientId: string; clientSecret: string } | null;
  mail: Schemas["MailChoice"];
}

async function idOf(space: SpaceChoice): Promise<string> {
  if (space.id !== null) return space.id;
  const body = { name: space.name };
  return (await send((init) => api.POST("/api/spaces", { body, ...init }))).value.id;
}

/** The account as wanted, added or changed. */
async function accountFor(connection: Connection | null, { kind, space }: Wanted): Promise<string> {
  const space_id = await idOf(space);
  if (!connection) {
    const body = { provider: "google", kind, space_id } as const;
    return (await send((init) => api.POST("/api/connections", { body, ...init }))).value.id;
  }
  if (connection.kind !== kind || connection.space_id !== space_id) {
    const body = { kind, space_id };
    await send((init) =>
      api.PATCH("/api/connections/{connection_id}", { ...at(connection.id), body, ...init }),
    );
  }
  return connection.id;
}

async function saveCodes(id: string, { clientId, clientSecret }: NonNullable<Wanted["codes"]>) {
  await saveValue(
    (init) => api.POST("/api/connections/{connection_id}/client/fields", { ...at(id), ...init }),
    JSON.stringify({ client_id: clientId, client_secret: clientSecret }),
  );
}

/** One call at a time, and why the last was refused. */
function useRun() {
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const run = async (call: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setRefused("");
    try {
      await call();
    } catch (error) {
      setRefused(connectRefusal(error));
    } finally {
      setBusy(false);
    }
  };
  return { busy, refused, run };
}

/** `from`: the page to come back to from the provider, null for Settings. `onAdded`: a new account is kept from here. */
export function useConnect(from: string | null, onAdded: (id: string) => void = () => undefined) {
  const queryClient = useQueryClient();
  const { busy, refused, run } = useRun();
  const read = () =>
    Promise.all(
      [connectionsQuery, spacesQuery].map(({ queryKey }) =>
        queryClient.invalidateQueries({ queryKey }),
      ),
    );
  const leave = async (id: string) => {
    const { address } = await send((init) =>
      api.POST("/api/connections/{connection_id}/sign-in", { ...at(id), ...init }),
    );
    leaveFor(address, from);
  };
  return {
    busy,
    refused,
    signIn: (id: string) => run(() => leave(id)),
    /** `onSaved`: the codes are in the vault, their fields may be emptied. */
    connect: (connection: Connection | null, wanted: Wanted, onSaved: () => void) =>
      run(async () => {
        // Read even when it is refused: the space may have been made before that
        const id = await accountFor(connection, wanted).finally(read);
        if (!connection) onAdded(id);
        // Said even when nothing changes: Jess then knows you chose
        await send((init) =>
          api.PUT("/api/connections/{connection_id}/mail", {
            ...at(id),
            body: wanted.mail,
            ...init,
          }),
        );
        if (wanted.codes) {
          await saveCodes(id, wanted.codes);
          onSaved();
          await read();
        }
        await leave(id);
      }),
  };
}
