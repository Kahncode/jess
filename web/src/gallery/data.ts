// The gallery's invented data: every name, address and event is made up.
import type { ApprovalProps } from "@/components/approval";
import type { Captured } from "@/components/capture";
import type { Connection } from "@/components/connections";
import type { DecisionProps } from "@/components/decision";
import type { FailureProps } from "@/components/failure";
import type { Item } from "@/components/item";
import type { Tab } from "@/components/nav";
import type { Step } from "@/components/timeline";
import type { WeekDay, WeekProps } from "@/components/week";

export const TABS: Tab[] = [
  { label: "Today", href: "#today", icon: "sun" },
  { label: "Inbox", href: "#inbox", icon: "inbox", count: 2 },
  { label: "Week", href: "#week", icon: "cal" },
  { label: "Projects", href: "#projects", icon: "folder" },
];

export const DAY: Item[] = [
  {
    id: "outline",
    time: "09:00",
    name: "Draft the workshop outline",
    note: "Northwind",
    length: "90 min",
    state: "open",
  },
  {
    id: "pricing",
    time: "11:00",
    name: "Review the pricing page",
    note: "Northwind",
    length: "45 min",
    state: "open",
  },
  {
    id: "bank",
    time: "14:30",
    name: "Call the bank about the rate",
    note: "Open 09:00 to 16:00",
    length: "20 min",
    state: "open",
  },
  {
    id: "parcel",
    time: "17:11",
    name: "Pick up the parcel",
    note: "On your way home",
    length: "10 min",
    state: "open",
  },
];

type Question = Omit<DecisionProps, "onAnswer" | "onDone">;

export const DENTIST: Question = {
  question: "Which time for the dentist?",
  why: "Thursday needs no travel: you work from home.",
  answers: {
    kind: "choose",
    options: [
      { id: "thu", label: "Thursday", detail: "16:30", note: "Suggested", shortcut: "1" },
      { id: "tue", label: "Tuesday 29/12", detail: "09:00", shortcut: "2" },
    ],
  },
  decideBy: { text: "Decide by 18:00 today: they hold both until then", soon: true },
};

export const LISBON: Question = {
  question: "You're in Lisbon next week. Which time zone?",
  why: "Your 07:00 brief moves with you. Calls with other people stay where they are.",
  answers: {
    kind: "choose",
    across: true,
    options: [
      { id: "lisbon", label: "Plan in Lisbon time" },
      { id: "home", label: "Keep home time" },
    ],
  },
  decideBy: { text: "Decide by Friday" },
};

export const WEEKLY: Question = {
  question: "Move the Northwind weekly to Thursday?",
  why: "Tuesday is your only free morning for the outline.",
  answers: {
    kind: "confirm",
    buttons: [
      { id: "move", label: "Move it", action: "plan" },
      { id: "leave", label: "Leave it", action: "close" },
    ],
  },
};

export const GIFT: Question = {
  question: "What should the gift cost at most?",
  why: "For Sam's birthday on Saturday.",
  answers: {
    kind: "fill",
    label: "Amount in euros",
    value: "60",
    hint: "Last year you spent 55.",
    numeric: true,
  },
};

export const FAILED: Omit<FailureProps, "onAnswer" | "onDone"> = {
  title: "The invoice check failed twice",
  why: "I'll try again at 14:00. Until it works, new invoices aren't saved to Taxes 2026.",
  answers: [
    { id: "try", label: "Try it now", action: "run" },
    { id: "stop", label: "Stop reminding me", action: "close" },
  ],
};

export const EMAIL: Omit<ApprovalProps, "onAnswer" | "onDone"> = {
  title: "Send this email",
  facts: [
    { name: "To", value: "accounts@contoso.example" },
    { name: "From", value: "Work account" },
    { name: "Subject", value: "Revised quote for March" },
    { name: "Attached", value: "quote-march-v2.pdf" },
  ],
  quoted: { name: "Text", text: "Hi Marta,\n\nHere is the revised quote for March." },
  answers: [
    { id: "send", label: "Send it", action: "send", shortcut: "y" },
    { id: "change", label: "Change it", action: "edit", shortcut: "e" },
    { id: "no", label: "Don't send", action: "close", shortcut: "n" },
  ],
  foot: "Expires in 2 days. No answer means no.",
};

export const CAPTURED: Captured[] = [
  { id: "train", name: "Book the train", became: "Task · 10 min" },
  { id: "boiler", name: "Boiler quotes", became: "Added to Home repairs" },
  { id: "invoice", name: "Ask about the invoice", became: "Waiting on Contoso" },
];

export const CONNECTIONS: Connection[] = [
  { id: "personal", name: "Personal calendar", health: { ok: true, seen: "Read 2 min ago" } },
  {
    id: "work",
    name: "Work calendar",
    health: { ok: false, why: "Can't be read, so tomorrow isn't planned" },
  },
];

export const STEPS: Step[] = [
  { id: "quotes", label: "Get quotes", column: 0, row: 0, status: "done" },
  { id: "compare", label: "Compare", column: 1, row: 0, status: "active", after: ["quotes"] },
  {
    id: "landlord",
    label: "Ask landlord",
    column: 1,
    row: 1,
    status: "waiting",
    after: ["quotes"],
  },
  {
    id: "book",
    label: "Book",
    column: 2,
    row: 0,
    status: "unplanned",
    after: ["compare", "landlord"],
  },
];

// Google's own calendar colors, as an event carries them
const CALENDAR = { work: "#039be5", home: "#0b8043", family: "#8e24aa", client: "#f4511e" };
const deepWork = [{ from: 8.5, to: 12 }];
const DAYS: WeekDay[] = [
  {
    name: "Mon 14",
    spare: 0.7,
    windows: deepWork,
    blocks: [
      { kind: "jess", from: 8.5, to: 11, name: "Workshop outline" },
      { kind: "google", from: 11.5, to: 12.5, name: "Northwind weekly", calendar: CALENDAR.work },
      { kind: "jess", from: 14, to: 15.5, name: "Pricing page" },
    ],
  },
  {
    name: "Tue 15",
    spare: 0.45,
    blocks: [
      { kind: "jess", from: 8.5, to: 10.5, name: "Workshop outline" },
      { kind: "travel", from: 12.1, to: 12.5, name: "Bike" },
      { kind: "google", from: 12.5, to: 13.5, name: "Lunch", calendar: CALENDAR.home },
      { kind: "travel", from: 13.5, to: 13.9, name: "Bike" },
      { kind: "jess", from: 14.5, to: 15.2, name: "Call the bank" },
    ],
  },
  {
    name: "Wed 16",
    spare: 0.85,
    windows: deepWork,
    blocks: [
      { kind: "jess", from: 9, to: 11.5, name: "Slides, first pass" },
      { kind: "google", from: 13, to: 14, name: "Design review", calendar: CALENDAR.work },
      { kind: "google", from: 15, to: 16.5, name: "School play", calendar: CALENDAR.family },
    ],
  },
  {
    name: "Thu 17",
    spare: 0.2,
    blocks: [
      { kind: "google", from: 9, to: 10, name: "Contoso kickoff", calendar: CALENDAR.client },
      { kind: "jess", from: 10.5, to: 12.5, name: "Tax papers" },
      { kind: "jess", from: 14, to: 16, name: "Slides, second pass" },
      { kind: "google", from: 16.5, to: 17.3, name: "Dentist", calendar: CALENDAR.home },
    ],
  },
  {
    name: "Fri 18",
    spare: 0,
    blocks: [],
    off: { title: "Time off", note: "Small tasks after 19:00" },
  },
];

export const WEEK: WeekProps = {
  days: DAYS,
  start: 8,
  hours: [9, 11, 13, 15, 17].map((at) => ({ at, label: `${String(at).padStart(2, "0")}:00` })),
};
