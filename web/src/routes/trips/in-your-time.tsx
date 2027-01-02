// What is inside is drawn by the clock you live by, home's or a trip's, as the Week is.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useMemo } from "react";

import { FormatContext, useFormat } from "@/shell/format";
import { awayQuery } from "./data";
import { yourFormat } from "./zones";

/** What is inside writes each time by the clock of where you will be then. */
export function InYourTime({ children }: { children: ReactNode }) {
  const format = useFormat();
  const { data: trips } = useQuery(awayQuery);
  const yours = useMemo(() => yourFormat(format, trips), [format, trips]);
  return <FormatContext value={yours}>{children}</FormatContext>;
}
