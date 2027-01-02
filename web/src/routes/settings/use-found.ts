// Your yes to what I found, and what follows it: nothing of yours goes to it before. Then its sign-in, its key, or its
// version, each as its own page has it, where whatever is left is asked for.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { foundQuery, type FoundView } from "@/routes/settings/found-data";
import {
  nextStep,
  type Service,
  serviceRefusal,
  servicesQuery,
} from "@/routes/settings/services-data";
import { findVersion, saveSecret, signInThere, tryService } from "@/routes/settings/use-service";
import { readAgain } from "@/shell/live";

/** What can follow at once. True: you are on your way to its site. */
async function carryOn(service: Service, key: string): Promise<boolean> {
  const step = nextStep(service);
  if (step === "sign-in") {
    await signInThere(service.id);
    return true;
  }
  if (step === "key" && key && !service.local) {
    await saveSecret(service.id, "key", key);
    await tryService(service.id);
  }
  if (step === "try") await tryService(service.id);
  if (step === "find") await findVersion(service.id);
  return false;
}

/** `onOpen`: it is a connection from now on, and its page asks for what is left, or for what failed after your yes. */
export function useConnectFound({ id, chat_id }: FoundView, onOpen: (serviceId: string) => void) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const connect = async (yes: Schemas["Yes"], key = "") => {
    if (busy) return;
    setBusy(true);
    setRefused("");
    try {
      const params = { path: { found_id: id } };
      const { value } = await send((init) =>
        api.POST("/api/mcp/found/{found_id}/connect", { params, body: yes, ...init }),
      );
      const left = await carryOn(value, key).catch(() => false);
      await readAgain(client, servicesQuery.queryKey, ["secrets"]);
      if (left) return;
      onOpen(value.id);
      void readAgain(client, foundQuery(id).queryKey, ["chat", chat_id]);
    } catch (error) {
      setRefused(serviceRefusal(error));
    } finally {
      setBusy(false);
    }
  };
  return { busy, refused, connect };
}
