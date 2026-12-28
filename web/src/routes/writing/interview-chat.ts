// The interview about how you write, as its chat shows it (daily-4-chats.js, Voice interview): where it is, and what it
// gathered so far.

import { useQuery } from "@tanstack/react-query";

import type { Schemas } from "@/api/client";
import { type Interview, interviewQuery, soFarQuery } from "./data";

/** What the interview makes: the name of what is beside its chat. */
export const INTERVIEW_TITLE = "How you write";

export interface InterviewChat {
  state: Interview["state"];
  /** Not read yet: null. */
  soFar: Schemas["InterviewSoFar"] | null;
}

/** The last interview when this chat is its own, else null. */
export function useInterviewOf(chatId: string): InterviewChat | null {
  const { data: interview } = useQuery(interviewQuery);
  const mine = interview?.chat_id === chatId;
  const { data: soFar = null } = useQuery({ ...soFarQuery, enabled: mine });
  return mine ? { state: interview.state, soFar } : null;
}

/** Under its question: where you are in it. */
export function questionOf({ soFar }: InterviewChat): string {
  const place = soFar?.asked ? `Question ${String(soFar.asked)} of about 10. ` : "";
  return `${place}Stop whenever you like.`;
}
