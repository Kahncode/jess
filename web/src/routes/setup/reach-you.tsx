// Onboarding, the notifications of this device (setup-onboarding-2.js), under the moments you have together: the button
// asks the browser, and what to do is said when it can't show any.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/button";
import { Card, Warning } from "@/components/surfaces";
import { PUSH_KEY, pushHereQuery } from "@/routes/settings/notifications-data";
import { Blocked } from "@/routes/settings/this-device";
import { NOT_TURNED_ON, useHere } from "@/routes/settings/use-here";

const THESE: Record<number, string> = { 1: "this", 2: "these two", 3: "these three" };

export function ReachYou({ moments }: { moments: number }) {
  const queryClient = useQueryClient();
  const { here, ask } = useHere();
  const { data: sent } = useQuery(pushHereQuery);
  const [failed, setFailed] = useState(false);
  const isOn = sent === true && here === "allowed";
  const able = here === "ask" || here === "allowed";
  const allow = async () => {
    setFailed(false);
    try {
      await ask();
    } catch {
      setFailed(true);
    }
    await queryClient.invalidateQueries({ queryKey: PUSH_KEY });
  };
  return (
    <Card>
      <h3>Let me reach you on this device</h3>
      <p className="muted">
        For {THESE[moments] ?? "these"}, your reminders, and what can&apos;t wait. Nothing else.
      </p>
      {able && sent !== undefined && !isOn && (
        <div className="row">
          <Button action="remind" onClick={() => void allow()}>
            Allow notifications
          </Button>
        </div>
      )}
      {isOn && (
        <p className="small" role="status">
          Notifications are on here.
        </p>
      )}
      <Blocked here={here} />
      {failed && <Warning>{NOT_TURNED_ON}</Warning>}
    </Card>
  );
}
