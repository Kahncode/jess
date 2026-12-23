// The recovery kit (features §4b, tech §2.8; D62): the command that shows it on the server, and the check code from its
// last line, which proves the current version is saved. The kit never comes through this app. The onboarding's step,
// the Inbox's card and Settings, Backups share what is here.

import { useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useCallback, useState } from "react";

import { api, dataOf, send, type Schemas } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { liveQuery } from "@/shell/live";
import { useSay } from "@/shell/undo-context";

export type Kit = Schemas["RecoveryKit"];

export const KIT_COMMAND = "sudo jess recovery-kit";

/** The current version, null while the vault doesn't answer. Its card follows it, so a change of one is of both. */
export const kitQuery = liveQuery({
  queryKey: ["recovery-kit"],
  queryFn: async () => dataOf(await api.GET("/api/recovery-kit")),
  tables: ["decisions"],
});

const REFUSED = {
  wrong_code:
    "That isn't the code of your current kit. Run the command again and type the code from its last line.",
  secrets_unavailable: "My vault doesn't answer, so I can't check the code. Try again.",
  vault_cannot_open: "I can't open my vault, so I can't check the code.",
  updating: "I'm updating, back shortly. Try again then.",
};

export function kitRefusal(error: unknown): string {
  return refusalText(error, REFUSED);
}

/** Check a code: right, the current version is saved everywhere, and the line says so; wrong, it throws. */
export function useCheckKit() {
  const say = useSay();
  const queryClient = useQueryClient();
  return useCallback(
    async (code: string) => {
      const written = await send((init) =>
        api.POST("/api/recovery-kit/check", { body: { check_code: code.trim() }, ...init }),
      );
      queryClient.setQueryData(kitQuery.queryKey, written.value);
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
      if (written.summary) say(written.summary);
    },
    [queryClient, say],
  );
}

/** The code being typed: its field's props, never corrected or kept by the browser. */
export function useCodeField() {
  const [code, setCode] = useState("");
  const field = {
    placeholder: "6 letters",
    value: code,
    maxLength: 50,
    required: true,
    autoComplete: "off",
    autoCapitalize: "characters",
    spellCheck: false,
    onChange: (event: { target: { value: string } }) => {
      setCode(event.target.value);
    },
  };
  return { code, field };
}

/** Check the code of a form where the kit is asked for, saying why when it is refused. */
export function useCodeForm() {
  const check = useCheckKit();
  const { code, field } = useCodeField();
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setRefused("");
    check(code)
      .catch((error: unknown) => {
        setRefused(kitRefusal(error));
      })
      .finally(() => {
        setBusy(false);
      });
  };
  return { submit, field, refused, busy };
}
