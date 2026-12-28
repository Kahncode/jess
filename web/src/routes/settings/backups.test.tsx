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

  const type = (field: HTMLElement, value: string) => fireEvent.input(field, { target: { value } });
  // As Cloudflare R2 gives it, with the bucket's name
  const address = "https://storage.example.com/home-copy";
  type(await screen.findByRole("textbox", { name: "Address" }), address);
  expect(screen.getByRole("textbox", { name: "Bucket" })).toHaveValue("home-copy");
  type(screen.getByRole("textbox", { name: "Key ID" }), "K004");
  type(screen.getByRole("textbox", { name: "Warn me at" }), "20 GB");
  const key = screen.getByLabelText<HTMLInputElement>("Key secret");
  type(key, KEY);
  // Another provider's words, the same fields: nothing typed is lost
  fireEvent.click(screen.getByRole("button", { name: "Backblaze B2" }));
  fireEvent.click(screen.getByRole("button", { name: "Test and save the bucket" }));

  expect(await screen.findByText(/as in step 2, then test again/)).toBeVisible();
  expect(screen.getByText("Nothing was saved.")).toBeVisible();
  expect(screen.queryByText("Then save your new kit")).not.toBeInTheDocument();
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Test and save the bucket" })).not.toHaveAttribute(
      "aria-disabled",
    );
  });
  fireEvent.click(screen.getByRole("button", { name: "Test and save the bucket" }));

  const newKit = await section("Then save your new kit");
  expect(await within(newKit).findByRole("textbox", { name: /^Check code/ })).toBeInTheDocument();
  expect(screen.getByText(/The bucket is saved.* recovery kit is still to be saved/)).toBeVisible();
  expect(await screen.findByRole("button", { name: "Set up the heartbeat" })).toBeInTheDocument();
  const value = { address: "storage.example.com", name: "home-copy", key_id: "K004", key: KEY };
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

it("asks which bucket when the address names another than the one typed", async () => {
  const jess = fakeOnboarding({ settings: { shortcuts: {}, backup_limit_gb: 5 } });
  renderAt("/settings/backups?open=bucket");
  const type = (label: string, value: string) =>
    fireEvent.input(screen.getByLabelText(label), { target: { value } });
  await screen.findByLabelText("Address");
  type("Bucket", "typed-one");
  type("Address", "https://storage.example.com/other-one");
  type("Key ID", "K004");
  type("Key secret", KEY);
  expect(screen.getByLabelText("Bucket")).toHaveValue("typed-one");
  fireEvent.click(screen.getByRole("button", { name: "Test and save the bucket" }));

  expect(await screen.findByRole("button", { name: "Use other-one" })).toBeInTheDocument();
  expect(jess.writes).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Use typed-one" }));

  expect(await screen.findByText(/The bucket is saved/)).toBeVisible();
  const value = { address: "storage.example.com", name: "typed-one", key_id: "K004", key: KEY };
  expect(jess.writes).toEqual([["POST /api/secure-fields/once", value]]);
});

it.each([
  ["/api/secure-fields/once", /I can't tell whether the bucket was saved/],
  ["/api/backups/bucket/fields", /so nothing was saved/],
  ["/api/settings", /The bucket is saved.*I couldn't save the size to warn you at/],
])("says what was saved when %s fails", async (path, said) => {
  fakeOnboarding({ settings: { shortcuts: {}, backup_limit_gb: 5 } });
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", (input: string | Request, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.url;
    const method = init?.method ?? (typeof input === "string" ? "GET" : input.method);
    if (method !== "GET" && new URL(url, location.origin).pathname === path)
      return Promise.resolve(Response.json({ error: "secrets_unavailable" }, { status: 503 }));
    return answer(input, init);
  });
  renderAt("/settings/backups?open=bucket");
  const typed = { Address: "storage.example.com", "Key ID": "K004", "Warn me at": "9 GB" };
  await screen.findByLabelText("Address");
  for (const [label, value] of Object.entries({ ...typed, "Key secret": KEY }))
    fireEvent.input(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Test and save the bucket" }));

  const found = await section("The test");
  await waitFor(() => {
    expect(found).toHaveTextContent(said);
  });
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
