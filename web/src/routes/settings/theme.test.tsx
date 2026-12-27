import { act, fireEvent, screen, within, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { LIVE_KEY, PREVIEW_MS } from "@/lib/theme";
import { renderAt } from "@/test/app";
import { fakeEventSource, type Sent, serve } from "@/test/fakes";

type ThemeView = Schemas["ThemeView"];

const LIMITS = { file_limit: 5_242_880, total_limit: 20_971_520, draft_theme_json: {} };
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
      const kept = { kept_at: "2026-12-20T09:00:00Z", files: theme.draft };
      theme = { ...theme, live: { ...kept, theme_json: theme.draft_theme_json } };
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
  const sent = jess(
    { draft, live: { kept_at: KEPT, files: draft, theme_json: {} }, ...LIMITS },
    true,
  );
  renderAt("/settings/theme");

  expect(await screen.findByRole("switch", { name: "Use my theme" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  await waitFor(() => {
    expect(themeHref()).toMatch(/^\/api\/theme\/live\//);
  });
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(themeHref()).toMatch(/^\/api\/theme\/draft\//);
  fireEvent.click(within(await screen.findByRole("status")).getByRole("button", { name: "Keep" }));

  await waitFor(() => {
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

it("names the assistant and shows its logo from the kept theme.json, and Jess's with ?theme=off", async () => {
  const draft = [
    { name: "theme.css", size: 4000 },
    { name: "jarvis.svg", size: 900 },
  ];
  const named = { name: "Jarvis", logo: "jarvis.svg" };
  const live = { kept_at: KEPT, files: draft, theme_json: named };
  jess({ draft, live, ...LIMITS }, true);
  const { unmount } = renderAt("/activity");

  const menu = await screen.findAllByRole("button", { name: "Jarvis's menu" });
  expect(document.title).toBe("Jarvis");
  expect(screen.getAllByText("Jarvis").length).toBeGreaterThan(0);
  // A plain image, never inlined: no script in an SVG logo runs
  const logo = menu[0]?.querySelector("img.logo");
  expect(logo?.getAttribute("src")).toBe(
    `/api/theme/live/jarvis.svg?v=${encodeURIComponent(KEPT)}`,
  );
  expect(document.querySelector("svg script, .logo svg")).toBeNull();
  unmount();

  sessionStorage.setItem("jess-theme-off", "1");
  renderAt("/activity");
  expect(await screen.findAllByRole("button", { name: "Jess's menu" })).not.toHaveLength(0);
  expect(document.querySelector("img.logo")).toBeNull();
});

it("previews the draft's name in this tab, and goes back to Jess after 15 seconds", async () => {
  const draft = [{ name: "theme.css", size: 4000 }];
  jess({ draft, live: null, ...LIMITS, draft_theme_json: { name: "Friday" } }, false);
  vi.useFakeTimers({ shouldAdvanceTime: true });
  renderAt("/settings/theme");

  fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
  expect(screen.getAllByRole("button", { name: "Friday's menu" })).not.toHaveLength(0);
  act(() => {
    vi.advanceTimersByTime(PREVIEW_MS);
  });

  expect(screen.getAllByRole("button", { name: "Jess's menu" })).not.toHaveLength(0);
  expect(document.title).toBe("Jess");
});

it("never loads a theme on the sign-in screen", async () => {
  localStorage.setItem(LIVE_KEY, KEPT);
  serve({ "GET /api/session": () => new Response(null, { status: 401 }) });
  renderAt("/settings/theme");

  expect(await screen.findByRole("heading", { name: /sign in/i })).toBeInTheDocument();
  expect(themeHref()).toBeNull();
});
