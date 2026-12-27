import { screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { MENU_ID } from "@/shell/menu";
import { navigation } from "@/shell/navigation";
import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";

// A settings page of its own, so the test holds whichever pages exist: Settings has its entry and its frame
vi.mock("@/screens", async (original) => {
  const screens = await original<typeof import("@/screens")>();
  const pages = [
    {
      id: "you",
      title: "You",
      about: "Your name",
      component: () => <p>Your name, home and time zone</p>,
    },
  ];
  return { ...screens, SETTINGS_PAGES: pages, NAVIGATION: navigation(screens.SCREENS, pages) };
});

beforeEach(() => {
  fakeEventSource();
  serve({ "GET /api/session": () => Response.json({ id: "s1" }) });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("lists Settings once it has a page, and shows its first page beside the list", async () => {
  renderAt("/settings");

  expect(await screen.findByText("Your name, home and time zone")).toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Settings" })).toHaveTextContent("You");
  const menu = [...document.querySelectorAll(`#${MENU_ID} a`)].map((link) => link.textContent);
  expect(menu).toEqual(["Chats", "Automations", "Brain", "Activity", "Settings"]);
});

it("has no page at an address no page has", async () => {
  renderAt("/settings/nope");
  expect(await screen.findByRole("heading", { name: "Nothing here" })).toBeInTheDocument();
});
