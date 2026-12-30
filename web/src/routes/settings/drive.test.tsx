// What Jess sees in a Drive (features §18b, D184): chosen on its page, less at once and more after a sign-in at Google,
// and each permission tested once back from there.

import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { leaveFor } from "@/lib/leaving";
import { renderAt } from "@/test/app";
import {
  connection,
  type FakeConnections,
  fakeConnections,
  PERMISSIONS,
} from "@/test/fake-connections";
import { fakeSettings, space } from "@/test/fake-settings";
import { fakeEventSource } from "@/test/fakes";

vi.mock("@/lib/leaving", async (original) => ({
  ...(await original<typeof import("@/lib/leaving")>()),
  leaveFor: vi.fn(),
}));

const PAGE = "/settings/connections?open=a&drive=true";
const SKI = "1Ski-invented-id";
const HOUSE = "1House-invented-id";
const FOLDERS = { sees: "folders" } as const;

beforeEach(() => {
  fakeEventSource();
  vi.mocked(leaveFor).mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

type More = Partial<Omit<Schemas["ConnectionView"], "drive">> & {
  drive?: Partial<Schemas["DriveChoice"]>;
};
function open(address: string, { drive, ...more }: More = {}, held: Partial<FakeConnections> = {}) {
  const choice = { sees: "made", write: false, folders: [], ...drive } as const;
  const google = fakeConnections({
    connections: [connection("a", { ...more, drive: { ...choice, folders: [...choice.folders] } })],
    folders: { [SKI]: "Ski week", [HOUSE]: "House" },
    ...held,
  });
  fakeSettings({ spaces: [space("p", "Personal")] }, google);
  renderAt(address);
  return google;
}
const press = async (name: RegExp | string) => {
  fireEvent.click(await screen.findByRole("button", { name }));
};
const choices = ({ writes }: FakeConnections) =>
  writes.filter(([path]) => path.startsWith("PUT")).map(([, body]) => body);

it("picks a folder by its link, then signs in at Google for it and comes back to the page", async () => {
  const google = open("/settings/connections?open=a");
  fireEvent.click(await screen.findByRole("link", { name: "Change what I see in Drive" }));
  await press(/^Also folders you pick/);
  expect(await screen.findByText(/My vault refuses the rest/)).toBeInTheDocument();
  await press("Add a folder");
  const field = screen.getByLabelText("The folder's link");
  fireEvent.change(field, { target: { value: "https://drive.google.com/file/d/1Ski/view" } });
  await press("Add");
  expect(await screen.findByRole("alert")).toHaveTextContent("isn't a folder's link");
  fireEvent.change(field, { target: { value: `https://drive.google.com/drive/folders/${SKI}` } });
  await press("Add");
  expect(await screen.findByText(/once you sign in at Google/)).toBeInTheDocument();
  await press("Sign in at Google");

  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith("https://accounts.google.com/sign-in", PAGE);
  });
  expect(choices(google)).toEqual([
    { sees: "folders", write: false, folders: [] },
    { sees: "folders", write: false, folders: [SKI] },
  ]);
});

it("takes less at once, without Google, and says that Google would still allow more", async () => {
  const google = open(PAGE, {
    granted: [...PERMISSIONS, "drive_write"],
    drive: { ...FOLDERS, folders: [SKI, HOUSE], write: true },
  });
  expect(await screen.findAllByText("With what is in it, 23 files")).toHaveLength(2);
  await press("Remove: Ski week");
  await waitFor(() => {
    expect(screen.queryByText("Ski week")).toBeNull();
  });
  expect(screen.getByText("House")).toBeInTheDocument();
  expect(screen.queryByText(/Google would let me do more/)).toBeNull();
  await press("Only files I make");

  expect(await screen.findByText(/Google would let me do more/)).toBeInTheDocument();
  expect(screen.queryByRole("switch", { name: "File things there too" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Sign in at Google" })).toBeNull();
  // The folders are kept for another time, and filing isn't
  expect(choices(google)).toEqual([
    { sees: "folders", write: true, folders: [HOUSE] },
    { sees: "made", write: false, folders: [HOUSE] },
  ]);
  expect(leaveFor).not.toHaveBeenCalled();
});

const READS = [...PERMISSIONS, "drive_read" as const];

it.each<[string, More, Partial<FakeConnections>, string, string[]]>([
  [
    "all of it",
    { granted: READS, drive: { ...FOLDERS, folders: [SKI] } },
    {},
    "It works",
    ["I can keep files in your Drive", "I can find the folders you picked"],
  ],
  [
    "a box left unticked",
    { missing: ["drive_meet"], drive: { sees: "meet" } },
    {},
    "One thing is missing",
    ["I can't read your notes from Google Meet", "I can keep files in your Drive"],
  ],
  [
    "Drive switched off",
    { granted: READS, drive: { sees: "all" } },
    { driveProblem: { problem: "api_switched_off", api: "files", project: "123456789012" } },
    "One thing is missing",
    ["Drive is off in your Google app"],
  ],
  [
    "a folder that is gone",
    { granted: READS, drive: { ...FOLDERS, folders: [SKI, "1Gone-invented-id"] } },
    {},
    "One thing is missing",
    ["I can't find a folder you picked", "I can read what you chose in Drive"],
  ],
])("says after the sign-in, on both pages: %s", async (_, account, held, title, texts) => {
  for (const address of [`${PAGE}&connected=a`, "/settings/connections?connected=a"]) {
    open(address, account, held);
    expect((await screen.findAllByRole("heading", { name: title })).length).toBeGreaterThan(0);
    for (const text of texts) expect(screen.getAllByText(text).length).toBeGreaterThan(0);
    cleanup();
  }
});
