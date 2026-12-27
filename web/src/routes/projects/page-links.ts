// The pages of the Brain that a text links to, `[[Marta]]`, by the name it uses: null for one with no page yet. Outside
// a page of the Brain there are none, and such a link is the text it is.

import { createContext } from "react";

export const PageLinks = createContext<ReadonlyMap<string, string | null> | null>(null);
