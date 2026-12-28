import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { Say, StepEnd } from "@/routes/setup/frame";
import { useStep } from "@/routes/setup/step";
import { SETUP_STEPS } from "@/routes/setup/steps";
import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { connection, fakeConnections } from "@/test/fake-connections";
import { backups, bucket } from "@/test/fake-backups";
import { kit, KIT_CODE } from "@/test/fake-kit";
import { fakeModels, PICKED } from "@/test/fake-models";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { automationOf, own, review } from "@/test/fake-rituals";
import { space } from "@/test/fake-settings";

const SAVED = kit({ saved_at: "2026-12-12T09:00:00Z" });
const STEPS = [...SETUP_STEPS];

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  SETUP_STEPS.splice(0, SETUP_STEPS.length, ...STEPS);
  vi.unstubAllGlobals();
});

const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

it("leads a fresh Jess from the setup code through each step to Today", async () => {
  const jess = fakeOnboarding({ signedIn: false });
  const { router } = renderAt("/");

  expect(await screen.findByText("1 of 11")).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/setup/sign-in");
  fireEvent.change(screen.getByRole("textbox", { name: "Setup code" }), {
    target: { value: "4F7K-29QM" },
  });
  press("Create a passkey");

  const name = await screen.findByRole("textbox", { name: "Name" });
  expect(screen.getByText("2 of 11")).toBeInTheDocument();
  expect(screen.getByRole("combobox", { name: "Time zone, from this device" })).toBeInTheDocument();
  fireEvent.change(name, { target: { value: "Alex" } });
  press("Continue");

  const code = await screen.findByRole("textbox", { name: /^Check code/ });
  expect(screen.getByText("sudo jess recovery-kit")).toBeInTheDocument();
  fireEvent.change(code, { target: { value: "WRONGS" } });
  press("Check the code");
  expect(await screen.findByText(/isn't the code of your current kit/)).toBeInTheDocument();
  fireEvent.change(code, { target: { value: KIT_CODE } });
  press("Check the code");

  expect(await screen.findByText("4 of 11")).toBeInTheDocument();
  await screen.findByRole("heading", { name: "Give me a model to think with" });
  press("Skip for now");

  expect(await screen.findByText("5 of 11")).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: "Money" }));
  press("Health");
  press("Continue");

  // Another way to plan is from your tasks alone
  expect(await screen.findByText("6 of 11")).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Connect Google" })).toBeInTheDocument();
  press("Skip for now");

  // The week Jess starts from is yours once you say so, changed or not
  expect(await screen.findByText("7 of 11")).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: /^Work, Monday/ })).toBeInTheDocument();
  press("Use this week");

  // Sorting needs a model, which was skipped
  expect(await screen.findByText("8 of 11")).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Set up models" })).toBeInTheDocument();
  press("Skip for now");

  // Without a calendar there is no plan to show: the step says so and goes on, and Settings lists it
  expect(await screen.findByText("9 of 11")).toBeInTheDocument();
  expect(await screen.findByText(/I have no calendar to put a plan in yet/)).toBeInTheDocument();
  press("Continue");

  expect(await screen.findByText("10 of 11")).toBeInTheDocument();
  expect(screen.getByText("Send, invite, share or delete")).toBeInTheDocument();
  press("Continue");

  // The last step goes on without a bucket: Settings lists it until there is one
  expect(await screen.findByText("11 of 11")).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Set up" })).toBeInTheDocument();
  press("Open Today");

  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/today");
  });
  expect(jess.writes.map(([key, body]) => [key, body])).toEqual([
    ["PATCH /api/settings", expect.objectContaining({ name: "Alex", home_place: null })],
    ["POST /api/recovery-kit/check", KIT_CODE],
    ["POST /api/onboarding/skip", { key: "models" }],
    ["PUT /api/onboarding/help", { spaces: ["Work", "Personal"], labels: ["Home", "Money"] }],
    ["POST /api/onboarding/skip", { key: "calendar" }],
    ["POST /api/onboarding/confirm", { key: "windows" }],
    ["POST /api/onboarding/skip", { key: "brain-dump" }],
    ["POST /api/onboarding/skip", { key: "first-plan" }],
    ["POST /api/onboarding/confirm", { key: "trust" }],
    [
      "POST /api/onboarding/finish",
      {
        keys: [
          "sign-in",
          "you",
          "recovery-kit",
          "models",
          "help",
          "calendar",
          "windows",
          "brain-dump",
          "first-plan",
          "trust",
          "backups",
          "feature:mail",
        ],
      },
    ],
  ]);
});

it("continues where you stopped, as Jess keeps it, and skips a step for now", async () => {
  // Another device named you and saved the kit: this one opens on the next step
  fakeOnboarding({
    settings: { shortcuts: {}, name: "Alex", home_time_zone: "Europe/Paris" },
    kit: SAVED,
  });
  const { router, unmount } = renderAt("/");
  expect(await screen.findByText("4 of 11")).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/setup/models");
  unmount();

  const jess = fakeOnboarding();
  renderAt("/");
  await screen.findByText("2 of 11");
  press("Skip for now");

  expect(await screen.findByText("3 of 11")).toBeInTheDocument();
  expect(jess.writes).toEqual([["POST /api/onboarding/skip", { key: "you" }]]);
  // Back goes to the step skipped; there is no way back to signing in
  fireEvent.click(await screen.findByRole("button", { name: "Back" }));
  await screen.findByText("2 of 11");
  expect(screen.queryByRole("button", { name: "Back" })).not.toBeInTheDocument();
});

it("lists a skipped step in Settings until it is done, and goes through it all again", async () => {
  fakeOnboarding(
    {
      spaces: [space("s1", "Work")],
      planned: true,
      kit: SAVED,
      backups: backups({ bucket: bucket() }),
      models: fakeModels({ choices: PICKED }),
      progress: {
        finished_at: "2026-12-20T10:00:00Z",
        marks: {
          you: "skipped",
          windows: "confirmed",
          "brain-dump": "confirmed",
          trust: "confirmed",
        },
      },
    },
    fakeConnections({ connections: [connection("g")] }),
  );
  const { router } = renderAt("/settings/you");

  expect(await screen.findByText("You skipped this one")).toBeInTheDocument();
  press("Set up");
  expect(await screen.findByText("2 of 11")).toBeInTheDocument();
  press("Back");
  await screen.findByText("You skipped this one");

  press("Go through it again");
  await screen.findByText("2 of 11");
  expect(router.state.location.pathname).toBe("/setup/you");
});

function Garden() {
  const { next } = useStep();
  return (
    <form
      className="contents"
      onSubmit={(event) => {
        event.preventDefault();
        next();
      }}
    >
      <Say title="Do you have a garden?">I plan around the seasons.</Say>
      <StepEnd go="Continue" />
    </form>
  );
}

const GARDEN = {
  id: "garden",
  order: 32,
  title: "Garden",
  done: null,
  skip: {},
  screen: Garden,
  news: { title: "Tell me about your garden?" },
};

it("takes a step a milestone adds, in its place, and asks about it once you finished", async () => {
  SETUP_STEPS.push({
    ...GARDEN,
    done: { query: { queryKey: ["garden"], queryFn: () => false }, is: Boolean },
  });
  fakeOnboarding({
    settings: { shortcuts: {}, name: "Alex", home_time_zone: "Europe/Paris" },
    kit: SAVED,
  });
  const { unmount } = renderAt("/");

  expect(await screen.findByRole("heading", { name: "Do you have a garden?" })).toBeInTheDocument();
  expect(screen.getByText("4 of 12")).toBeInTheDocument();
  unmount();

  // Finished before this release: one card for it, none for the steps done, nor for the kit, which has its own
  const jess = fakeOnboarding({
    settings: { shortcuts: {}, name: "Alex", home_time_zone: "Europe/Paris" },
    spaces: [space("s1", "Work")],
    progress: {
      finished_at: "2026-12-01T10:00:00Z",
      marks: {
        "sign-in": "met",
        you: "met",
        models: "met",
        help: "met",
        calendar: "met",
        windows: "met",
        "brain-dump": "met",
        "first-plan": "met",
        trust: "met",
        backups: "met",
      },
    },
  });
  const { router } = renderAt("/");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/today");
  });
  await waitFor(() => {
    expect(jess.writes).toEqual([
      [
        "POST /api/onboarding/news",
        { news: [{ key: "garden", title: "Tell me about your garden?", line: null }] },
      ],
    ]);
  });
});

it("shows the rituals this release has, with their times, and keeps them", async () => {
  const mine = review({ id: "mine", name: "Money", parts: [own("a", "Spending", "Look")] });
  const jess = fakeOnboarding({
    settings: { shortcuts: {}, region_override: "GB" },
    rituals: [review(), mine],
    automations: [automationOf(review())],
  });
  const { router } = renderAt("/setup/routines");

  expect(await screen.findByRole("heading", { name: "A moment together" })).toBeInTheDocument();
  expect(screen.getByText("10 of 12")).toBeInTheDocument();
  expect(screen.queryByText("Money")).toBeNull();
  expect(await screen.findByRole("switch", { name: "Weekly review" })).toBeChecked();
  press("Weekly review: Fri 16:00");
  expect(screen.getByRole("button", { name: "Follows my hours" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  press("Keep these");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/trust");
  });
  expect(jess.writes).toEqual([["POST /api/onboarding/confirm", { key: "routines" }]]);
});
