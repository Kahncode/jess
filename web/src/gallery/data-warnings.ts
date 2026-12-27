// The gallery's approvals whose address is new, or doesn't fit the person (D133), after daily-1-warnings.js: every name
// and address is made up.
import { EMAIL } from "@/gallery/data";

const foot = "Expires today at 18:00. No answer means no.";

/** You know another address of theirs: the first answer sends there. */
export const IMITATED: typeof EMAIL = {
  title: "Send this email",
  largeWarning: {
    wrong: "This isn't Anna's usual address",
    compare: [
      {
        label: "This email goes to",
        value: [
          { text: "anna@bake", differs: false },
          { text: "rr", differs: true },
          { text: "y.example", differs: false },
        ],
      },
      {
        label: "Anna's usual address",
        value: [
          { text: "anna@bake", differs: false },
          { text: "r", differs: true },
          { text: "y.example", differs: false },
        ],
      },
    ],
    why: "One letter is different. People who pretend to be someone else often do this.",
  },
  facts: [
    { name: "From", value: "Personal account" },
    { name: "Subject", value: "The cake for Saturday" },
  ],
  quoted: {
    name: "Text",
    text: "Hi Anna,\n\nYes to the lemon one, for 12 people. I pick it up on Saturday at 10:00.",
  },
  answers: [
    { id: "usual", label: "Send to the usual address", action: "confirm" },
    { id: "yes", label: "Send to the new one anyway", action: "confirm" },
    { id: "no", label: "Don't send", action: "close", shortcut: "n" },
  ],
  foot,
};

/** There is no other address to send it to: no comes first. */
export const UNKNOWN: typeof EMAIL = {
  title: "Send this email",
  largeWarning: {
    wrong: "This may not be Paul Berg",
    compare: [
      {
        label: "This email goes to",
        value: [
          { text: "paul.berg.contoso@", differs: false },
          { text: "freemail.example", differs: true },
        ],
      },
      { label: "Contoso writes from", value: [{ text: "contoso.example", differs: true }] },
    ],
    why: "It's a free mailbox, not one of Contoso's. You've never written to this address.",
  },
  facts: [
    { name: "From", value: "Work account" },
    { name: "Subject", value: "The signed contract" },
    { name: "Attached", value: "contract-contoso.pdf" },
  ],
  quoted: { name: "Text", text: "Hello Paul,\n\nHere is the signed contract." },
  answers: [
    { id: "no", label: "Don't send", action: "close", shortcut: "n" },
    { id: "yes", label: "Send it anyway", action: "confirm" },
  ],
  foot,
};

/** Only new: a note under it, and the card is as any other. */
export const FIRST: typeof EMAIL = {
  ...EMAIL,
  facts: [
    {
      name: "To",
      value: "lena.holm@fabrikam.example",
      note: "You've never written to this address.",
    },
    { name: "From", value: "Work account" },
    { name: "Subject", value: "Your visit on Thursday" },
  ],
  quoted: {
    name: "Text",
    text: "Hello Lena,\n\nThursday at 14:00 works. I will meet you at the entrance.",
  },
  tick: "Don't ask again to email lena.holm@fabrikam.example",
  foot,
};
