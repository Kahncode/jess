// A stand-in for the recovery kit of Jess's vault: its version, whether it is saved, and the one code that saves it.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

export const KIT_CODE = "KXQWPT";

export function kit(more: Partial<Schemas["RecoveryKit"]> = {}): Schemas["RecoveryKit"] {
  return { version: 3, made_at: "2026-12-12T08:00:00Z", saved_at: null, ...more };
}

/** The kit's routes, on `held.kit`; `onSaved` once its code was right. */
export function kitAnswers(
  held: { kit: Schemas["RecoveryKit"] | null },
  onSaved: (code: string) => void = () => undefined,
): Record<string, Answer> {
  return {
    "GET /api/recovery-kit": () => Response.json(held.kit),
    "POST /api/recovery-kit/check": (_, sent) => {
      const { check_code: code } = sent.body as { check_code: string };
      if (!held.kit || code !== KIT_CODE)
        return Response.json({ error: "wrong_code", detail: "Refused" }, { status: 422 });
      held.kit = { ...held.kit, saved_at: "2026-12-12T09:00:00Z" };
      onSaved(code);
      const summary = `Kit version ${String(held.kit.version)} is saved`;
      return Response.json({ change_set_id: null, summary, value: held.kit });
    },
  };
}
