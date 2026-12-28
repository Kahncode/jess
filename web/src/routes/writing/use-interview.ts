// Starting the interview about how you write, or going on with it: your sent emails are read first, then its chat opens.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useCallback, useEffect, useState } from "react";

import { api, send } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { type Interview, interviewQuery } from "./data";

export function useInterview() {
  const { data: interview = null } = useQuery(interviewQuery);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  // You asked for it here: its chat opens as soon as there is nothing left to read
  const [waiting, setWaiting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const opened = useCallback(
    ({ chat_id }: Interview) => {
      setBusy(false);
      setWaiting(chat_id === null);
      if (chat_id === null) return;
      void queryClient.invalidateQueries({ queryKey: ["chats"] });
      void navigate({ to: "/chats", search: { open: chat_id } });
    },
    [queryClient, navigate],
  );
  const failed = useCallback((error: unknown) => {
    setBusy(false);
    setWaiting(false);
    setRefused(refusalText(error, {}));
  }, []);
  const begin = useCallback(async () => {
    const { interview: begun } = await send((init) => api.POST("/api/writing/interview", init));
    queryClient.setQueryData(interviewQuery.queryKey, begun);
    return begun;
  }, [queryClient]);
  const start = () => {
    setBusy(true);
    setRefused("");
    begin().then(opened, failed);
  };
  const problem = interview?.state === "ready" ? interview.problem : null;
  // When your emails couldn't be read, you say whether to go on without them
  const opens = waiting && interview?.state === "ready" && problem === null && !busy;
  useEffect(() => {
    if (opens) begin().then(opened, failed);
  }, [opens, begin, opened, failed]);
  return { interview, problem, busy, refused, start };
}
