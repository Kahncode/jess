// Beside an approval about emails (daily-1-mail.js): the words a meeting was agreed in, read from the mailbox when the
// card is open, and how a reply was written. An email is anyone's words: plain text, with whose it is.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { api, dataOf } from "@/api/client";
import { OutsideLink } from "@/components/outside-link";
import { Outside } from "@/components/surfaces";
import { Part } from "@/routes/inbox/beside";
import { spokenWhen } from "@/routes/inbox/time-words";
import { HOW_YOU_WRITE } from "@/routes/writing/data";
import { useFormat } from "@/shell/format";

const emailQuery = (id: string) => ({
  queryKey: ["mail", "email", id],
  queryFn: async () =>
    dataOf(await api.GET("/api/mail/emails/{email_id}", { params: { path: { email_id: id } } })),
  // An email doesn't change
  staleTime: Infinity,
});

/** The email that settled it. */
export function WhereAgreed({ emailId }: { emailId: string }) {
  const format = useFormat();
  const { data: email, error } = useQuery(emailQuery(emailId));
  if (!email)
    return (
      error && (
        <Part title="Where you agreed">
          <p className="muted">I can&apos;t read the email now. Look at it in your mailbox.</p>
        </Part>
      )
    );
  const who = email.yours ? "You" : ([email.sender_name, email.sender].find(Boolean) ?? "Someone");
  return (
    <Part title="Where you agreed">
      <Outside source={`${who}, ${spokenWhen(format, email.at)}`}>
        <p className="note-text">{email.text}</p>
      </Outside>
      <p className="small">
        {email.cut && "There is more of it in your mailbox. "}
        <OutsideLink href={email.link}>Open the email</OutsideLink>
      </p>
    </Part>
  );
}

/** Under what is beside a reply. */
export function HowWritten() {
  return (
    <p className="small muted">
      Written the way you write, as it is on{" "}
      <Link className="link" to="/settings/$page" params={{ page: HOW_YOU_WRITE }}>
        How you write
      </Link>
      .
    </p>
  );
}
