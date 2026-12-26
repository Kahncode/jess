// A place's name and address on a screen (D103): Google's own words, with "Google Maps" beside them as its terms ask, or
// yours while it doesn't answer.

import { useGoogleText } from "./places";

/** `googleId`: of a place from Google Maps, null for any other. `words`: what Jess keeps of it. */
export function PlaceName({ googleId, words }: { googleId: string | null; words: string }) {
  const found = useGoogleText(googleId);
  if (!found) return words;
  return (
    <>
      {found} <span className="small muted">Google Maps</span>
    </>
  );
}
