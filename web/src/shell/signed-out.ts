// What the app does once this device's session has ended: it forgets what the device kept, then asks to sign in.

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useCallback } from "react";

import { sessionEnded } from "@/lib/session";

/** The session ended: forget what the device kept, and sign in. */
export function useSignedOut() {
  const queryClient = useQueryClient();
  const router = useRouter();
  return useCallback(() => {
    // Away from the screens first, so none reads again what is being forgotten
    void router
      .navigate({ to: "/sign-in", search: { next: router.state.location.href } })
      .then(() => sessionEnded(queryClient));
  }, [queryClient, router]);
}
