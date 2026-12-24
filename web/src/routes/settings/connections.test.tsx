import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { opensSecret } from "@/routes/settings/connections-data";
import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeSettings, secret } from "@/test/fake-settings";

const VALUE = "sk-typed-4f1d";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("lists the secrets of no connection, and says where the open one goes", async () => {
  fakeSettings({
    secrets: [
      secret("a", "OpenRouter key"),
      {
        ...secret("b", "Backup bucket key"),
        kind: "bucket_key",
        allowed_hosts: ["s3.example.com"],
      },
      secret("c", "Slack token", false),
    ],
  });
  renderAt("/settings/connections");

  const list = await screen.findByRole("region", { name: "Keys and logins" });
  expect(
    within(list)
      .getAllByRole("button")
      .map((row) => row.textContent),
  ).toEqual(["OpenRouter key", "Backup bucket key"]);
  fireEvent.click(within(list).getByRole("button", { name: "Backup bucket key" }));

  const pane = await screen.findByRole("region", { name: "Backup bucket key" });
  expect(pane).toHaveTextContent("Goes only toyour bucket at s3.example.com");
});

it("posts a new value to its one-time path alone, and keeps it nowhere on the page", async () => {
  const jess = fakeSettings({ secrets: [secret("a", "OpenRouter key")] });
  const card = { kind: "secrets.expiring", matter_key: "secrets.expiring:a" };
  // As "Replace it" on its card opens it
  const address = opensSecret(card, { template: "choose", option: "renew" });
  const { queryClient } = renderAt(address ?? "");

  const field = await screen.findByLabelText("New OpenRouter key");
  fireEvent.change(field, { target: { value: ` ${VALUE}\n` } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  await waitFor(() => {
    expect(screen.queryByLabelText("New OpenRouter key")).toBeNull();
  });
  expect(jess.writes).toEqual([
    ["POST /api/secrets/a/fields", {}],
    ["POST /api/secure-fields/once", VALUE],
  ]);
  const cached = queryClient.getQueryCache().getAll();
  expect(JSON.stringify(cached.map((query) => query.state.data))).not.toContain(VALUE);
  expect(document.documentElement.outerHTML).not.toContain(VALUE);
});

it.each([
  ["opens a connection's secret, which the list leaves out", "b", ["Slack token"]],
  ["opens no other secret in place of one that is gone", "gone", []],
])("%s", async (_, id, open) => {
  fakeSettings({ secrets: [secret("a", "OpenRouter key"), secret("b", "Slack token", false)] });
  renderAt(`/settings/connections?open=${id}&replace=true`);

  await screen.findByRole("region", { name: "Keys and logins" });
  const panes = screen.queryAllByRole("region", { name: /^(OpenRouter key|Slack token)$/ });
  expect(panes.map((pane) => pane.getAttribute("aria-label"))).toEqual(open);
  expect(screen.queryAllByLabelText(/^New /)).toHaveLength(open.length);
});

it("deletes a secret only once confirmed, with nothing to undo", async () => {
  const jess = fakeSettings({ secrets: [secret("a", "OpenRouter key")] });
  renderAt("/settings/connections?open=a");

  fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
  expect(jess.writes).toEqual([]);
  const dialog = screen.getByRole("dialog", { name: "Delete OpenRouter key?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));

  expect(await screen.findByText("Deleted OpenRouter key")).toBeInTheDocument();
  expect(jess.writes).toEqual([["DELETE /api/secrets/a", undefined]]);
  expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
  expect(await screen.findByText(/None yet/)).toBeInTheDocument();
});

it("brings each lost key back with its new value and a test call, and says why one isn't back", async () => {
  const lost = { missing_since: "2026-12-20T08:00:00Z" };
  const jess = fakeSettings({
    secrets: [
      { ...secret("a", "OpenRouter key"), ...lost },
      {
        ...secret("b", "Google, work account", false),
        ...lost,
        kind: "oauth_token",
        connection: "google:w",
      },
      { ...secret("c", "Heartbeat addresses"), ...lost, back_at: "2026-12-20T09:00:00Z" },
    ],
    refusals: [[422, "key_refused"]],
  });
  renderAt("/settings/connections");

  expect(await screen.findByRole("heading", { name: "2 to bring back" })).toBeInTheDocument();
  expect(screen.getByText("For my models. Working again")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Keys and logins" })).toBeNull();
  // An account's is a sign-in, never a key to type
  expect(screen.getByRole("button", { name: /^Sign in at Google/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /^Enter the key/ }));

  const enter = async (value: string) => {
    fireEvent.change(await screen.findByLabelText("New OpenRouter key"), { target: { value } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
  };
  await enter("sk-mistyped");
  expect(await screen.findByRole("alert")).toHaveTextContent("its service refused it");
  expect(screen.getByRole("heading", { name: "2 to bring back" })).toBeInTheDocument();

  await enter(VALUE);
  expect(await screen.findByRole("heading", { name: "1 to bring back" })).toBeInTheDocument();
  expect(jess.writes.slice(-3)).toEqual([
    ["POST /api/secrets/a/fields", {}],
    ["POST /api/secure-fields/once", VALUE],
    ["POST /api/secrets/a/try", undefined],
  ]);
});

it.each([
  ["bucket_key", "/settings/backups?open=bucket"],
  ["heartbeat_url", "/settings/backups?open=heartbeat"],
  ["maps_key", "/settings/connections?open=maps-key"],
] as const)("brings a %s back through its setup, which tests it", async (kind, setup) => {
  const lost = { missing_since: "2026-12-20T08:00:00Z", kind };
  fakeSettings({ secrets: [{ ...secret("b", "What was lost"), ...lost }] });
  const { router } = renderAt("/settings/connections");

  fireEvent.click(await screen.findByRole("button", { name: /^Enter the key/ }));

  await waitFor(() => {
    expect(router.state.location.href).toBe(setup);
  });
  expect(screen.queryByLabelText("New What was lost")).toBeNull();
});

it("asks for no key while the old vault is there, and says how to start again without it", async () => {
  fakeSettings({
    secrets: [{ ...secret("a", "OpenRouter key"), missing_since: "2026-12-20T08:00:00Z" }],
    vault: "cannot_open",
  });
  renderAt("/settings/connections");

  fireEvent.click(await screen.findByRole("button", { name: /^Enter the key/ }));

  expect(await screen.findByText("sudo jess new-vault")).toBeInTheDocument();
  expect(screen.queryByLabelText("New OpenRouter key")).toBeNull();
});
