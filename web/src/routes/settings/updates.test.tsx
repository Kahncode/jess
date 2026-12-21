import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeEventSource, type Sent, serve } from "@/test/fakes";

const UPDATES: Schemas["UpdatesView"] = {
  version: "0.14.0",
  installed_at: "2026-12-12T03:02:00Z",
  mode: "auto",
  waiting: null,
  history: [
    {
      version: "0.14.0",
      at: "2026-12-12T03:02:00Z",
      outcome: "updated",
      from_version: "0.13.1",
      notes: "Features\n- the week opens faster (abc1234)",
    },
    {
      version: "0.13.2",
      at: "2026-12-10T03:00:00Z",
      outcome: "rolled_back",
      from_version: "0.13.1",
      notes: "",
    },
  ],
};

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows the version and its history, and asks first once told to", async () => {
  const sent: Sent[] = [];
  serve({
    "GET /api/session": () => Response.json({ id: "s" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, theme_enabled: false }),
    "GET /api/spaces": () => Response.json([]),
    "GET /api/updates": () => Response.json(UPDATES),
    "PATCH /api/settings": (_, request) => {
      sent.push(request);
      return Response.json({ change_set_id: "c1", summary: "Updates ask first", value: {} });
    },
  });
  renderAt("/settings/updates");

  expect(await screen.findByRole("heading", { name: "Version 0.14.0" })).toBeInTheDocument();
  expect(screen.getByText(/Nothing newer yet/)).toBeInTheDocument();
  expect(screen.getByText("Didn't start properly, so I went back to 0.13.1")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "See what changed" })).toHaveLength(1);

  fireEvent.click(screen.getByRole("button", { name: "See what changed" }));
  expect(screen.getByRole("listitem")).toHaveTextContent("the week opens faster (abc1234)");

  expect(screen.getByRole("button", { name: /Install it at night/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.click(screen.getByRole("button", { name: /Ask me first/ }));
  expect(await screen.findByText("Updates ask first")).toBeInTheDocument();
  expect(sent.map((request) => request.body)).toEqual([{ update_mode: "ask" }]);
});
