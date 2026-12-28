// What to do when this device's browser can't show notifications (features §22), in Settings and in the onboarding.

import type { Here } from "@/lib/push-device";
import { useAssistant } from "@/lib/theme";

/** What to do when this browser can't show any now. */
export function Blocked({ here }: { here: Here }) {
  const { name } = useAssistant();
  if (here === "blocked")
    return (
      <p className="small" role="status">
        This browser blocks them. Open its settings for this site, from the icon beside the address
        or, for the installed app, in your device&apos;s settings. Allow notifications there, then
        come back.
      </p>
    );
  if (here === "on-home-screen")
    return (
      <div className="small grid gap-1">
        <p>On an iPhone or iPad, they come once {name} is on your home screen:</p>
        <ol className="news">
          <li>Press Share in Safari, then Add to Home Screen.</li>
          <li>Open {name} from its new icon, and sign in.</li>
          <li>Come back to this page there, and turn them on.</li>
        </ol>
      </div>
    );
  if (here === "none") return <p className="small">This browser can&apos;t show notifications.</p>;
  return null;
}
