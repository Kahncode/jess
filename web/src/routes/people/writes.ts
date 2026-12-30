// What you change of a person: when they can be reached, their addresses, how often to keep in touch, and someone new.
// Each shows on the undo line.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type Schemas } from "@/api/client";
import { type Call, useWrite, type Written } from "@/shell/undo-context";

const person = (id: string) => ({ params: { path: { person_id: id } } });
const address = (id: string) => ({ params: { path: { address_id: id } } });

export function usePeopleWrites() {
  const write = useWrite();
  const queryClient = useQueryClient();
  const send = async <T extends Written>(call: Call<T>): Promise<T> => {
    const done = await write(call);
    void queryClient.invalidateQueries({ queryKey: ["can-happen"] });
    // Shown before the form closes
    await queryClient.invalidateQueries({ queryKey: ["people"] });
    return done;
  };
  return {
    add: (name: string) => send((init) => api.POST("/api/people", { body: { name }, ...init })),
    setHours: (id: string, body: Schemas["NewOpening"]) =>
      send((init) => api.PUT("/api/people/{person_id}/hours", { ...person(id), body, ...init })),
    anyTime: (id: string) =>
      send((init) => api.DELETE("/api/people/{person_id}/hours", { ...person(id), ...init })),
    /** Null: no longer. */
    keepInTouch: (id: string, every_days: number | null) =>
      send((init) =>
        api.PUT("/api/people/{person_id}/keep-in-touch", {
          ...person(id),
          body: { every_days },
          ...init,
        }),
      ),
    confirmAddress: (id: string) =>
      send((init) => api.POST("/api/addresses/{address_id}/confirm", { ...address(id), ...init })),
    removeAddress: (id: string) =>
      send((init) => api.DELETE("/api/addresses/{address_id}", { ...address(id), ...init })),
  };
}

const REFUSED: Record<string, string> = {
  person_not_found: "This person was removed since.",
  address_not_found: "This address changed since. Here they are as they are now.",
  updating: "I'm updating, so nothing can change until I'm back.",
};

/** Sends one write at a time, and says why one was refused. `send` gives whether it went through. */
export function useSending() {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const send = async (write: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setRefused("");
    try {
      await write();
      return true;
    } catch (error) {
      const code = error instanceof ApiError ? error.code : null;
      setRefused(REFUSED[code ?? ""] ?? "I couldn't change this. Try again.");
      void queryClient.invalidateQueries({ queryKey: ["people"] });
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, refused, setRefused, send };
}
