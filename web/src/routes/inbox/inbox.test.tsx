import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { FakeEventSource, held } from "@/test/fakes";
import {
  DENTIST,
  FAILURE,
  fillRent,
  inboxTests,
  keysShown,
  LISBON,
  press,
  QUOTE,
  RENT,
  tap,
} from "@/test/inbox";

inboxTests();

const ANSWERS: [string, Schemas["DecisionView"], () => void, Schemas["Answer"]][] = [
  [
    "a choice by touch",
    DENTIST,
    () => {
      tap(/^Thursday/);
    },
    { template: "choose", option: "thu" },
  ],
  [
    "a choice by key",
    DENTIST,
    () => {
      press("2");
    },
    { template: "choose", option: "tue" },
  ],
  [
    "a yes or no by touch",
    LISBON,
    () => {
      tap(/Keep home time/);
    },
    { template: "confirm", confirmed: false },
  ],
  [
    "a yes or no by key",
    LISBON,
    () => {
      press("1");
    },
    { template: "confirm", confirmed: true },
  ],
  [
    "a value by touch",
    RENT,
    () => {
      fillRent();
      tap(/Save/);
    },
    { template: "fill_in", value: "1200" },
  ],
  [
    "a value by key",
    RENT,
    () => {
      fillRent();
      fireEvent.submit(screen.getByRole("textbox", { name: "Rent (EUR)" }));
    },
    { template: "fill_in", value: "1200" },
  ],
  [
    "an action to allow by touch",
    QUOTE,
    () => {
      tap(/Send it/);
    },
    { template: "approve", approved: true },
  ],
  [
    "an action to allow by key",
    QUOTE,
    () => {
      press("n");
    },
    { template: "approve", approved: false },
  ],
  [
    "a failure by key",
    FAILURE,
    () => {
      press("2");
    },
    { template: "choose", option: "stop" },
  ],
];

describe("the Inbox", () => {
  it.each(ANSWERS)("answers %s in one go, and undoes it", async (_, open, answer, expected) => {
    const jess = fakeJess([open]);
    renderAt("/inbox");
    expect(await screen.findAllByText(open.payload.title)).not.toHaveLength(0);

    answer();

    expect(await screen.findByText(`Answered ${open.id}`)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Nothing needs you." })).toBeInTheDocument();
    expect(jess.state.posted).toEqual([
      { id: open.id, key: expect.any(String) as unknown, body: { version: 1, answer: expected } },
    ]);
    tap("Undo");
    expect(await screen.findByText(`Undid ${open.id}`)).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: new RegExp(open.payload.title) }),
    ).toBeVisible();
  });

  it("never lets a fast second tap or a question's key answer the action to allow next", async () => {
    const jess = fakeJess([DENTIST, QUOTE]);
    renderAt("/inbox");
    const thursday = await screen.findByRole("button", { name: /^Thursday/ });
    expect(keysShown()).toEqual(["1", "2"]);

    fireEvent.click(thursday);
    fireEvent.click(thursday);
    const send = await screen.findByRole("button", { name: /Send it/ });
    expect(keysShown()).toEqual(["y", "n"]);
    fireEvent.click(send);
    press("1");
    press("2");
    expect(document.querySelector(".inbox-scroll [data-answering]")).toBeNull();

    vi.setSystemTime(Date.now() + 1000);
    press("n");
    await waitFor(() => {
      expect(jess.state.posted.map((post) => [post.id, post.body.answer])).toEqual([
        ["dentist", { template: "choose", option: "thu" }],
        ["quote", { template: "approve", approved: false }],
      ]);
    });
  });

  it("drops a card answered on another device as it happens", async () => {
    const jess = fakeJess([DENTIST, LISBON]);
    renderAt("/inbox");
    await screen.findByRole("button", { name: /^Thursday/ });
    expect(screen.getByLabelText("2 waiting")).toBeInTheDocument();

    jess.state.open = [LISBON];
    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["decisions"] });
    });

    expect(await screen.findByRole("button", { name: /Plan in Lisbon time/ })).toBeInTheDocument();
    expect(screen.queryByText("Which time for the dentist?")).toBeNull();
    expect(screen.getByLabelText("1 waiting")).toBeInTheDocument();
  });

  it("keeps an answered card away when a read asked for before the answer comes after it", async () => {
    const { state } = fakeJess([DENTIST, LISBON]);
    renderAt("/inbox");
    await screen.findByRole("button", { name: /^Thursday/ });
    const read = held();
    state.slowRead = read.until;
    state.open = [DENTIST, LISBON, RENT];
    const { calls } = vi.mocked(fetch).mock;
    const before = calls.length;
    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["decisions"] });
    });
    await waitFor(() => {
      expect(calls.length).toBeGreaterThan(before);
    });

    tap(/^Thursday/);
    await screen.findByText("Answered dentist");
    read.release();
    // The late read is in, with its new card
    await screen.findByText("How much is the new rent?");
    expect(screen.queryByText("Which time for the dentist?")).toBeNull();
  });

  it("shows a card's text as text, never as HTML", async () => {
    const html = '<img src="x" onerror="alert(1)"><script>alert(1)</script>';
    fakeJess([
      card("question", {
        template: "choose",
        title: `Pick ${html}`,
        line: `**Why** ${html} [here](javascript:alert(1))`,
        options: [
          { key: "a", label: html, suggested: false },
          { key: "b", label: "B", suggested: false },
        ],
      }),
      card("allow", {
        template: "approve",
        title: html,
        facts: [{ label: html, value: html }],
        warning: `Look ${html}`,
        yes_label: html,
        no_label: "No",
      }),
    ]);
    renderAt("/inbox");
    expect(await screen.findAllByText(`Pick ${html}`)).not.toHaveLength(0);
    const [, allow] = document.querySelectorAll(".inbox-row");
    if (allow) fireEvent.click(allow);
    expect(await screen.findByRole("button", { name: /^No/ })).toBeInTheDocument();

    expect(document.querySelector("img, script, [onerror], a[href^='javascript']")).toBeNull();
  });

  it("says when it can't show a card, and takes no answer to it", async () => {
    const unknown = { template: "rank", title: "Rank these" } as unknown as Schemas["Payload"];
    fakeJess([card("new", unknown)]);
    renderAt("/inbox");

    expect(await screen.findByText(/doesn't know this kind of card/)).toBeInTheDocument();
    const buttons = [...document.querySelectorAll(".inbox-scroll button")];
    expect(buttons.map(({ textContent }) => textContent)).toEqual(["Talk about itc"]);
  });
});

describe("an update's card", () => {
  it("says no answer waits, and shows what changed beside it", async () => {
    const update = card(
      "update",
      {
        template: "approve",
        title: "Install this update",
        facts: [{ label: "Version", value: "0.15.0. You have 0.14.0" }],
        warning: null,
        yes_label: "Install it tonight",
        no_label: "Skip this version",
      },
      { kind: "updates.install" },
    );
    const waiting = { version: "0.15.0", answer: null, notes: "Fixes\n- <b>a moved routine</b>" };
    fakeJess([update], {
      "GET /api/updates": () => Response.json({ waiting }),
    });
    renderAt("/inbox");

    expect(await screen.findByText(/No answer means it waits/)).toBeInTheDocument();
    expect(await screen.findByRole("listitem")).toHaveTextContent("<b>a moved routine</b>");
    expect(screen.getByRole("link", { name: "Change that" })).toHaveAttribute(
      "href",
      "/settings/updates",
    );
  });
});
