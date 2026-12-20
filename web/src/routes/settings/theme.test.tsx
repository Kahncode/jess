import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { LIVE_KEY, PREVIEW_MS } from "@/lib/theme";
import { renderAt } from "@/test/app";
import { fakeEventSource, type Sent, serve } from "@/test/fakes";

type ThemeView = Schemas["ThemeView"];

const LIMITS = { file_limit: 5_242_880, total_limit: 20_971_520 };
const KEPT = "2026-12-12T10:00:00Z";
const themeHref = () => document.getElementById("jess-theme")?.getAttribute("href") ?? null;

function jess(view: ThemeView, on: boolean) {
  const sent: { path: string; sent: Sent }[] = [];
  let theme = view;
  serve({
    "GET /api/session": () => Response.json({ id: "s" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, theme_enabled: on }),
    "GET /api/spaces": () => Response.json([]),
    "GET /api/theme": () => Response.json(theme),
    "PUT /api/theme/draft/*": (url, request) => {
      sent.push({ path: url.pathname, sent: request });
      theme = {
        ...theme,
        draft: [...theme.draft, { name: url.pathname.split("/").at(-1) ?? "", size: 10 }],
      };
      return Response.json(theme);
    },
    "POST /api/theme/keep": (url, request) => {
      sent.push({ path: url.pathname, sent: request });
      theme = { ...theme, live: { kept_at: "2026-12-20T09:00:00Z", files: theme.draft } };
      return Response.json({ change_set_id: "c1", summary: "Kept your theme", value: theme });
    },
  });
  return sent;
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("previews the draft, and Keep makes it the live theme", async () => {
  const draft = [{ name: "theme.css", size: 4000 }];
  const sent = jess({ draft, live: { kept_at: KEPT, files: draft }, ...LIMITS }, true);
  renderAt("/settings/theme");

  expect(await screen.findByRole("switch", { name: "Use my theme" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  await vi.waitFor(() => {
    expect(themeHref()).toMatch(/^\/api\/theme\/live\//);
  });
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(themeHref()).toMatch(/^\/api\/theme\/draft\//);
  fireEvent.click(within(await screen.findByRole("status")).getByRole("button", { name: "Keep" }));

  await vi.waitFor(() => {
    expect(themeHref()).toBe(
      `/api/theme/live/theme.css?v=${encodeURIComponent("2026-12-20T09:00:00Z")}`,
    );
  });
  expect(sent.map((s) => s.path)).toEqual(["/api/theme/keep"]);
  expect(await screen.findByText("Kept your theme")).toBeInTheDocument();
});

it("goes back after 15 seconds on any screen, and keeps nothing", async () => {
  const draft = [{ name: "theme.css", size: 4000 }];
  const sent = jess({ draft, live: null, ...LIMITS }, false);
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { router } = renderAt("/settings/theme");
  fireEvent.click(await screen.findByRole("button", { name: "Preview" }));

  await act(() => router.navigate({ to: "/activity" }));
  act(() => {
    vi.advanceTimersByTime(PREVIEW_MS);
  });

  expect(themeHref()).toBeNull();
  expect(screen.queryByText(/Previewing/)).not.toBeInTheDocument();
  expect(sent).toEqual([]);
});

it("uploads a chosen file to the draft, as it is", async () => {
  const sent = jess({ draft: [], live: null, ...LIMITS }, false);
  renderAt("/settings/theme");
  const css = new File(["body { color: red }"], "theme.css", { type: "text/css" });

  fireEvent.change(await screen.findByLabelText("Choose files"), { target: { files: [css] } });

  expect(await screen.findByText("theme.css")).toBeInTheDocument();
  expect(sent.map((s) => [s.path, s.sent.body])).toEqual([
    ["/api/theme/draft/theme.css", "body { color: red }"],
  ]);
});

it("never loads a theme on the sign-in screen", async () => {
  localStorage.setItem(LIVE_KEY, KEPT);
  serve({ "GET /api/session": () => new Response(null, { status: 401 }) });
  renderAt("/settings/theme");

  expect(await screen.findByRole("heading", { name: /sign in/i })).toBeInTheDocument();
  expect(themeHref()).toBeNull();
});
