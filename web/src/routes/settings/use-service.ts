// What you change of an MCP server that runs on Jess's own server: one write at a time, and why the last was refused.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send } from "@/api/client";
import { saveValue } from "@/lib/secure-field";
import { refusalText } from "@/routes/settings/data";
import {
  nextStep,
  REFUSALS,
  type Service,
  servicesQuery,
  type Tool,
} from "@/routes/settings/services-data";
import { readAgain } from "@/shell/live";

type Written = Promise<{ value: unknown }>;

export function useService(service: Service) {
  const client = useQueryClient();
  // What is under way, in words, for what takes a while
  const [busy, setBusy] = useState<string | null>(null);
  const [refused, setRefused] = useState("");
  const at = { params: { path: { server_id: service.id } } };
  const run = async (words: string, call: () => Promise<unknown>) => {
    if (busy !== null) return false;
    setBusy(words);
    setRefused("");
    try {
      await call();
      return true;
    } catch (error) {
      setRefused(refusalText(error, REFUSALS));
      return false;
    } finally {
      await readAgain(client, servicesQuery.queryKey, ["secrets"]);
      setBusy(null);
    }
  };
  const start = () =>
    send((init) => api.POST("/api/mcp/servers/{server_id}/try", { ...at, ...init }));
  /** Once nothing else is missing, it is started at once: that is what you came for. */
  const thenStart = async (written: Written) => {
    const { value } = await written;
    if (nextStep(value as Service) === "try") await start();
  };
  const tool = (id: string) => ({ params: { path: { server_id: service.id, tool_id: id } } });
  return {
    busy,
    refused,
    find: () =>
      run("Looking it up", () =>
        send((init) => api.POST("/api/mcp/servers/{server_id}/version", { ...at, ...init })),
      ),
    accept: (offered: string) =>
      run("Getting it ready", () =>
        thenStart(
          send((init) =>
            api.POST("/api/mcp/servers/{server_id}/version/accept", {
              ...at,
              body: { offered },
              ...init,
            }),
          ),
        ),
      ),
    start: () => run("Starting it", start),
    saveKey: (variable: string, value: string) =>
      run("Saving it", () =>
        saveValue(
          (init) =>
            api.POST("/api/mcp/servers/{server_id}/keys/{variable}/fields", {
              params: { path: { server_id: service.id, variable } },
              ...init,
            }),
          value,
        ),
      ),
    setHosts: (hosts: string[]) =>
      run("Saving it", () =>
        send((init) =>
          api.PUT("/api/mcp/servers/{server_id}/hosts", { ...at, body: { hosts }, ...init }),
        ),
      ),
    setCopies: (copies: boolean) =>
      run("Saving it", () =>
        send((init) =>
          api.PATCH("/api/mcp/servers/{server_id}", {
            ...at,
            body: { links_only: !copies },
            ...init,
          }),
        ),
      ),
    pick: ({ id }: Tool, on: boolean) =>
      run("Saving it", () =>
        send((init) =>
          api.PUT("/api/mcp/servers/{server_id}/tools/{tool_id}", {
            ...tool(id),
            body: { on },
            ...init,
          }),
        ),
      ),
    acceptTool: ({ id }: Tool, offered: string) =>
      run("Saving it", () =>
        send((init) =>
          api.POST("/api/mcp/servers/{server_id}/tools/{tool_id}/accept", {
            ...tool(id),
            body: { offered },
            ...init,
          }),
        ),
      ),
    remove: () =>
      run("Removing it", () =>
        send((init) => api.DELETE("/api/mcp/servers/{server_id}", { ...at, ...init })),
      ),
  };
}

export type ServiceWrites = ReturnType<typeof useService>;
