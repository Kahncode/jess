// The app's formatter (src/lib/format.ts), in the browser's locale or the region Settings overrides it with.

import { createContext, useContext } from "react";

import { Formatter, formatLocale } from "@/lib/format";

export const FormatContext = createContext<Formatter>(new Formatter(formatLocale()));

/** The formatter of every date, time and amount a screen writes. */
export function useFormat(): Formatter {
  return useContext(FormatContext);
}
