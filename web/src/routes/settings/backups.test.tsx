import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { backups, bucket } from "@/test/fake-backups";
import { kit, KIT_CODE } from "@/test/fake-kit";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { secret } from "@/test/fake-settings";
import { fakeEventSource } from "@/test/fakes";

const KEY = "bucket-key-typed-4f1d";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const section = async (name: string) => {
  const heading = await screen.findByRole("heading", { name });
  const found = heading.closest("section");
  if (!found) throw new Error(`${name} heads no section`);
  return found;
};

it("says whether the current kit is saved, and takes its code until it is", async () => {
  fakeOnboarding({ kit: kit({ version: 4 }) });
  renderAt("/settings/backups");

  const code = await screen.findByRole("textbox", { name: "Check code, from the last line" });
  expect(screen.getByText(/It isn't saved yet/)).toBeInTheDocument();
  fireEvent.change(code, { target: { value: KIT_CODE } });
  fireEvent.click(screen.getByRole("button", { name: "Check the code" }));

  expect(await screen.findByText(/You checked its code the same day/)).toBeInTheDocument();
  expect(code).not.toBeInTheDocument();
});

it("shows the latest backups, where they go, and how to come back from a lost server", async () => {
  fakeOnboarding({
    backups: backups({
      bucket: bucket(),
      off_site_every_minutes: 15,
      last_test: { outcome: "passed", at: new Date().toISOString() },
    }),
    secrets: [{ ...secret("b", "Backup bucket key"), kind: "bucket_key" }],
    settings: { shortcuts: {}, backup_limit_gb: 5, locale: "en-GB", region_override: "GB" },
  });
  renderAt("/settings/backups");

  const latest = await section("Latest backups");
  expect(latest).toHaveTextContent(/On this serverJust now\. Every change/);
  expect(latest).toHaveTextContent(/In your bucketToday .*Every 15 min, kept for good/);
  await waitFor(() => {
    expect(latest).toHaveTextContent("Size1.2 GB of your 5 GB limit");
  });
  expect(latest).toHaveTextContent("Last testToday: restored and checked");
  const where = await section("Where they go");
  expect(where).toHaveTextContent("Bucketjess-backupsAddressstorage.example.com");
  expect(screen.getByText("sudo jess restore")).toBeInTheDocument();
  fireEvent.click(await within(where).findByRole("button", { name: "Replace Bucket key" }));
  // The key is replaced with its bucket, tested again
  expect(await screen.findByRole("textbox", { name: "Address" })).toHaveValue(
    "storage.example.com",
  );
});

it("names the step that fixes a failed test, then saves the bucket and asks for the new kit", async () => {
  const jess = fakeOnboarding({
    kit: kit({ saved_at: "2026-12-12T09:00:00Z" }),
    tests: [{ write_read: "cannot_write" }],
    settings: { shortcuts: {}, backup_limit_gb: 5 },
  });
  const { queryClient } = renderAt("/settings/backups");
  fireEvent.click(await screen.findByRole("button", { name: "Set up" }));

  const type = (field: HTMLElement, value: string) =>
    fireEvent.change(field, { target: { value } });
  type(await screen.findByRole("textbox", { name: "Address" }), "https://storage.example.com/");
  type(screen.getByRole("textbox", { name: "Key ID" }), "K004");
  type(screen.getByRole("textbox", { name: "Warn me at" }), "20 GB");
  const key = screen.getByLabelText<HTMLInputElement>("Key secret");
  type(key, KEY);
  // Another provider's words, the same fields: nothing typed is lost
  fireEvent.click(screen.getByRole("button", { name: "Backblaze B2" }));
  fireEvent.click(screen.getByRole("button", { name: "Test the bucket" }));

  expect(await screen.findByText(/as in step 2, then test again/)).toBeVisible();
  expect(screen.queryByText("Then save your new kit")).not.toBeInTheDocument();
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Test the bucket" })).not.toHaveAttribute(
      "aria-disabled",
    );
  });
  fireEvent.click(screen.getByRole("button", { name: "Test the bucket" }));

  const newKit = await section("Then save your new kit");
  expect(await within(newKit).findByRole("textbox", { name: /^Check code/ })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Set up the heartbeat" })).toBeInTheDocument();
  const value = { address: "storage.example.com", name: "jess-backups", key_id: "K004", key: KEY };
  await waitFor(() => {
    expect(jess.writes).toEqual([
      ["POST /api/secure-fields/once", value],
      ["POST /api/secure-fields/once", value],
      ["PATCH /api/settings", { backup_limit_gb: 20 }],
    ]);
  });
  expect(key.value).toBe("");
  const cached = queryClient.getQueryCache().getAll();
  expect(JSON.stringify(cached.map((query) => query.state.data))).not.toContain(KEY);
  expect(document.documentElement.outerHTML).not.toContain(KEY);
});

const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

const ADDRESSES = {
  alive: "https://hc-ping.com/first-4f1d",
  backups: "https://hc-ping.com/second-9c2e",
};

it("shows where each sign goes and when it last arrived, says when one stopped, and changes them", async () => {
  const signs = { addresses: ADDRESSES, alive_at: minutesAgo(3), backups_at: minutesAgo(200) };
  fakeOnboarding({ backups: backups({ bucket: bucket(), heartbeat: signs }) });
  renderAt("/settings/backups");

  const heartbeat = await section("Heartbeat");
  expect(heartbeat).toHaveTextContent(`I am runningLast sign 3 min ago${ADDRESSES.alive}`);
  expect(heartbeat).toHaveTextContent(/Backups reach the bucketNo sign since/);
  expect(heartbeat).toHaveTextContent(ADDRESSES.backups);
  fireEvent.click(within(heartbeat).getByRole("button", { name: "Change the addresses" }));

  const second = await screen.findByLabelText("Address of the second check");
  expect(second).toHaveValue(ADDRESSES.backups);
  // An ordinary field, not a hidden one
  expect(second).toHaveAttribute("type", "text");
});

it("saves the heartbeat's addresses once a test sign reached each", async () => {
  const jess = fakeOnboarding({
    backups: backups({ bucket: bucket() }),
    signs: [{ alive: null, backups: "no_check" }],
  });
  renderAt("/settings/backups");
  fireEvent.click(await screen.findByRole("button", { name: "Set up the heartbeat" }));

  const first = await screen.findByLabelText("Address of the first check");
  fireEvent.change(first, { target: { value: ADDRESSES.alive } });
  fireEvent.change(screen.getByLabelText("Address of the second check"), {
    target: { value: ADDRESSES.backups },
  });
  const send = () => screen.getByRole("button", { name: "Send a test sign to each" });
  fireEvent.click(send());
  expect(await screen.findByText(/from the check of step 2, then test again/)).toBeVisible();
  await waitFor(() => {
    expect(send()).not.toHaveAttribute("aria-disabled");
  });
  fireEvent.click(send());

  expect(await screen.findByText("The second sign arrived")).toBeVisible();
  const path = "PUT /api/backups/heartbeat";
  expect(jess.writes).toEqual([
    [path, ADDRESSES],
    [path, ADDRESSES],
  ]);
});
