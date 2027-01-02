// The onboarding's steps and the features worth trying, fixed in each release (features §4b). A milestone adds its step
// here, and nothing else changes: the wizard, its count, Settings, You and the Inbox's card read this list
// (docs/guides/frontend-screens.md, Adding an onboarding step).

import { AboutYouStep } from "@/routes/setup/about-you-step";
import { BackupsStep } from "@/routes/setup/backups-step";
import { BrainDumpStep } from "@/routes/setup/brain-dump-step";
import { CalendarStep } from "@/routes/setup/calendar-step";
import { FirstPlanStep } from "@/routes/setup/first-plan-step";
import { firstPlanQuery } from "@/routes/setup/first-plan/data";
import { HelpStep } from "@/routes/setup/help-step";
import { HomeRouteStep } from "@/routes/setup/home-route-step";
import { KitStep } from "@/routes/setup/kit-step";
import { ModelsStep } from "@/routes/setup/models-step";
import { RoutinesStep } from "@/routes/setup/routines-step";
import { SignInStep } from "@/routes/setup/sign-in-step";
import { onboardingQuery } from "@/routes/setup/progress";
import { doneWhen, type Feature, type SetupStep } from "@/routes/setup/step";
import { TrustStep } from "@/routes/setup/trust-step";
import { WindowsStep } from "@/routes/setup/windows-step";
import { connectionsQuery, isConnected } from "@/routes/connect/data";
import { choicesQuery, isPicked } from "@/routes/models/data";
import { backupsQuery } from "@/routes/settings/backups-data";
import { homeRouteQuery } from "@/routes/settings/home-route-data";
import { kitQuery } from "@/routes/settings/recovery-kit";
import { isShipped, routinesQuery } from "@/routes/routines/data";
import { settingsQuery, spacesQuery } from "@/shell/queries";

export const SETUP_STEPS: SetupStep[] = [
  {
    id: "sign-in",
    order: 10,
    title: "Sign in",
    // Done for anyone who sees the others
    done: null,
    skip: false,
    screen: SignInStep,
    open: true,
  },
  {
    id: "you",
    order: 20,
    title: "About you",
    done: doneWhen(settingsQuery, (s) => Boolean(s.name && s.home_time_zone)),
    skip: {},
    screen: AboutYouStep,
    news: { title: "What should I call you?", line: "Your name, home and time zone." },
  },
  {
    id: "recovery-kit",
    order: 30,
    title: "Recovery kit",
    done: doneWhen(kitQuery, (kit) => Boolean(kit?.saved_at)),
    skip: { label: "Later", note: "It stays in your Inbox until it's done." },
    screen: KitStep,
    // Its card is in the Inbox until the kit is saved, whatever you did here
    news: false,
  },
  {
    id: "models",
    order: 35,
    title: "Models",
    done: doneWhen(choicesQuery, isPicked),
    skip: { note: "Until then I can't talk, or sort what you tell me." },
    screen: ModelsStep,
    news: {
      title: "Give me a model to think with?",
      line: "A key from OpenRouter, and two models to pick, each with its price.",
    },
  },
  {
    id: "help",
    order: 40,
    title: "What to help with",
    done: doneWhen(spacesQuery, (spaces) => spaces.length > 0),
    skip: {},
    screen: HelpStep,
    news: {
      title: "What should I help with?",
      line: "Your spaces, and the parts of your life to make room for.",
    },
  },
  {
    id: "calendar",
    order: 50,
    title: "Calendars and mail",
    done: doneWhen(connectionsQuery, (connections) => connections.some(isConnected)),
    skip: { note: "Without a calendar I plan from your tasks alone." },
    screen: CalendarStep,
    news: {
      title: "Connect your calendars and mail?",
      line: "I plan around what is already there. About 5 minutes. Mail can be left out.",
    },
  },
  {
    id: "windows",
    order: 60,
    title: "Your windows",
    // There from the start, so only you can say they fit
    done: doneWhen(onboardingQuery, (progress) => progress.marks.windows === "confirmed"),
    skip: {},
    screen: WindowsStep,
    news: { title: "When do you do what?", line: "Your work, deep work and personal hours." },
    wide: true,
  },
  {
    id: "brain-dump",
    order: 70,
    title: "Brain dump",
    // What you say here is a note like any other, so only going on from it says that this is done
    done: doneWhen(onboardingQuery, (progress) => progress.marks["brain-dump"] === "confirmed"),
    skip: {},
    screen: BrainDumpStep,
    news: {
      title: "What is on your mind?",
      line: "Say it or type it, in any order. I sort it and show you what I understood.",
    },
  },
  {
    id: "first-plan",
    order: 80,
    title: "First plan",
    done: doneWhen(firstPlanQuery, ({ kept }) => kept),
    skip: { label: "Not yet" },
    screen: FirstPlanStep,
    news: {
      title: "Shall I plan the rest of your week?",
      line: "You see it before anything goes in your calendar.",
    },
  },
  {
    id: "routines",
    order: 90,
    title: "Routines",
    // Keeping them turns them on, and only you can say they fit
    done: doneWhen(onboardingQuery, (progress) => progress.marks.routines === "confirmed"),
    when: doneWhen(routinesQuery, (routines) => routines.some(isShipped)),
    skip: {},
    screen: RoutinesStep,
    news: {
      title: "When shall I check in with you?",
      line: "At times that follow your hours. Between them I stay quiet unless something can't wait.",
    },
  },
  {
    id: "trust",
    order: 100,
    title: "Trust",
    // Nothing to choose here: going on says you read it
    done: doneWhen(onboardingQuery, (progress) => progress.marks.trust === "confirmed"),
    skip: {},
    screen: TrustStep,
    news: {
      title: "When do I ask you first?",
      line: "What I do by myself, and what waits for you.",
    },
  },
  {
    id: "home-route",
    order: 105,
    title: "Browse from home",
    done: doneWhen(homeRouteQuery, (route) => route.turned_on),
    skip: {},
    screen: HomeRouteStep,
    // Jess proposes it by itself, once a site refused it (jess/commands/home_route/suggesting.py)
    news: false,
  },
  {
    id: "backups",
    order: 110,
    title: "Backups",
    done: doneWhen(backupsQuery, (backups) => backups.bucket !== null),
    // Its own button goes on without it, and Settings lists it until it is done
    skip: false,
    screen: BackupsStep,
    news: {
      title: "Keep a copy of your backups somewhere safe?",
      line: "In storage you own, in case you lose the server.",
    },
  },
];

export const FEATURES: Feature[] = [
  {
    id: "import",
    title: "Bring your things from another assistant?",
    line: "Tasks and how to work with you come over one part at a time, and you say yes to each.",
    // Its card has Bring it over beside the brain dump
    step: "brain-dump",
    // Going through what you bring takes a model
    when: doneWhen(choicesQuery, isPicked),
  },
  {
    // Marked as met once you choose what Jess may do in a mailbox (jess/commands/mail/choosing.py)
    id: "mail",
    title: "Connect your mail too?",
    line: "It is in the Google account you connected. You choose what I may do with it.",
    step: "calendar",
    when: doneWhen(connectionsQuery, (connections) =>
      connections.some((each) => isConnected(each) && !each.mail.choice.on),
    ),
  },
];
