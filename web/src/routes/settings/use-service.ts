// What you change of a service you connected: one write at a time, and why the last was refused.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { leaveFor } from "@/lib/leaving";
import { saveValue } from "@/lib/secure-field";
import {
  nextStep,
  type Service,
  type ServiceKey,
  serviceRefusal,
  servicesQuery,
  type Tool,
} from "@/routes/settings/services-data";
import { readAgain } from "@/shell/live";

type Run = (words: string, call: () => Promise<unknown>) => Promise<boolean>;

/** One call at a time, in words, for what takes a while; then the services are read again. */
export function useServiceRun() {
  const client = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const [refused, setRefused] = useState("");
  const run: Run = async (words, call) => {
    if (busy !== null) return false;
    setBusy(words);
    setRefused("");
    try {
      await call();
      return true;
    } catch (error) {
      setRefused(serviceRefusal(error));
      return false;
    } finally {
      await readAgain(client, servicesQuery.queryKey, ["secrets"]);
      setBusy(null);
    }
  };
  return { busy, refused, run };
}

const at = (id: string) => ({ params: { path: { server_id: id } } });

/** It lists its tools: what says that it works. */
export const tryService = (id: string) =>
  send((init) => api.POST("/api/mcp/servers/{server_id}/try", { ...at(id), ...init }));

export const findVersion = (id: string) =>
  send((init) => api.POST("/api/mcp/servers/{server_id}/version", { ...at(id), ...init }));

/** Leave for its site, which sends you back to Connections. */
export async function signInThere(id: string): Promise<void> {
  const { address } = await send((init) =>
    api.POST("/api/mcp/servers/{server_id}/sign-in", { ...at(id), ...init }),
  );
  leaveFor(address, null);
}

/** Of a service on the web: its key, or the two codes of an app of yours there, as one value. */
export const saveSecret = (id: string, what: "key" | "app", value: string) =>
  saveValue(
    (init) =>
      api.POST("/api/mcp/servers/{server_id}/fields/{what}", {
        params: { path: { server_id: id, what } },
        ...init,
      }),
    value,
  );

/** Once nothing else is missing, it is started at once: that is what you came for. */
async function thenStart(written: Promise<{ value: Service }>) {
  const { value } = await written;
  if (nextStep(value) === "try") await tryService(value.id);
}

/** What brings it to work: its version or its description, its key, its sign-in. */
function connecting({ id }: Service, run: Run) {
  return {
    find: () => run("Looking it up", () => findVersion(id)),
    accept: (offered: string) =>
      run("Getting it ready", () =>
        thenStart(
          send((init) =>
            api.POST("/api/mcp/servers/{server_id}/version/accept", {
              ...at(id),
              body: { offered },
              ...init,
            }),
          ),
        ),
      ),
    acceptApi: (offered: string) =>
      run("Getting it ready", () =>
        thenStart(
          send((init) =>
            api.POST("/api/mcp/apis/{server_id}/accept", { ...at(id), body: { offered }, ...init }),
          ),
        ),
      ),
    readApi: () =>
      run("Reading it again", () =>
        send((init) => api.POST("/api/mcp/apis/{server_id}/read", { ...at(id), ...init })),
      ),
    start: () => run("Trying it", () => tryService(id)),
    signIn: () => run("Opening its site", () => signInThere(id)),
    saveCodes: (codes: { client_id: string; client_secret: string | null }) =>
      run("Saving them", async () => {
        await saveSecret(id, "app", JSON.stringify(codes));
        await signInThere(id);
      }),
    saveKey: ({ variable }: ServiceKey, value: string) =>
      run("Saving it", async () => {
        if (variable === null) {
          await saveSecret(id, "key", value);
          await tryService(id);
          return;
        }
        await saveValue(
          (init) =>
            api.POST("/api/mcp/servers/{server_id}/keys/{variable}/fields", {
              params: { path: { server_id: id, variable } },
              ...init,
            }),
          value,
        );
      }),
  };
}

/** What you change of it afterwards. */
function changing({ id }: Service, run: Run) {
  const tool = (tool_id: string) => ({ params: { path: { server_id: id, tool_id } } });
  return {
    change: (body: Schemas["ServerChange"]) =>
      run("Saving it", () =>
        send((init) => api.PATCH("/api/mcp/servers/{server_id}", { ...at(id), body, ...init })),
      ),
    setHosts: (hosts: string[]) =>
      run("Saving it", () =>
        send((init) =>
          api.PUT("/api/mcp/servers/{server_id}/hosts", { ...at(id), body: { hosts }, ...init }),
        ),
      ),
    pick: (picked: Tool, on: boolean) =>
      run("Saving it", () =>
        send((init) =>
          api.PUT("/api/mcp/servers/{server_id}/tools/{tool_id}", {
            ...tool(picked.id),
            body: { on },
            ...init,
          }),
        ),
      ),
    acceptTool: (picked: Tool, offered: string) =>
      run("Saving it", () =>
        send((init) =>
          api.POST("/api/mcp/servers/{server_id}/tools/{tool_id}/accept", {
            ...tool(picked.id),
            body: { offered },
            ...init,
          }),
        ),
      ),
    remove: () =>
      run("Removing it", () =>
        send((init) => api.DELETE("/api/mcp/servers/{server_id}", { ...at(id), ...init })),
      ),
  };
}

export function useService(service: Service) {
  const { busy, refused, run } = useServiceRun();
  return { busy, refused, ...connecting(service, run), ...changing(service, run) };
}

export type ServiceWrites = ReturnType<typeof useService>;
