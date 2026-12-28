// A person's page: when they can be reached, and their addresses.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeBrain, page } from "@/test/fake-brain";
import { hoursOf, person } from "@/test/fake-people";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

const PAGE = "people/Marta.md";
const REACHED = "When Marta can be reached";
const DATES = [{ on: "2026-12-25", ranges: [] }];

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** Marta's page. Each write is kept, and changes her as Jess would; Undo puts her back. */
async function open(more: Partial<Schemas["PersonView"]>) {
  const held = { marta: person("marta", { name: "Marta", page: PAGE, ...more }) };
  const before = held.marta;
  const sent: [string, unknown][] = [];
  const written = (change: Partial<Schemas["PersonView"]>, name: string, body: unknown) => {
    sent.push([name, body]);
    held.marta = { ...held.marta, ...change };
    return Response.json({ change_set_id: "c1", summary: name, value: held.marta });
  };
  fakeBrain([page(PAGE, { kind: "person", text: "Your contact at Contoso." })], {
    "GET /api/settings": () =>
      Response.json({ shortcuts: {}, region_override: "GB", home_time_zone: "Europe/Paris" }),
    "GET /api/people": () => Response.json([person("other", { name: "Marta" }), held.marta]),
    "PUT /api/people/marta/hours": (_, { body }) =>
      written(
        { hours: body as Schemas["PersonHours"], hours_said_on: "2026-12-27" },
        "hours",
        body,
      ),
    "DELETE /api/people/marta/hours": (_, { body }) => written({ hours: null }, "any", body),
    "POST /api/addresses/a2/confirm": (_, { body }) =>
      written(
        { addresses: held.marta.addresses.map((each) => ({ ...each, claimed_by: null })) },
        "confirm",
        body,
      ),
    "POST /api/activity/*/undo": () => {
      held.marta = before;
      return Response.json({ change_set_id: "c2", summary: "Undone" });
    },
  });
  renderAt(`/brain?open=${encodeURIComponent(PAGE)}`);
  return { sent, hours: within(await screen.findByRole("region", { name: REACHED })) };
}

/** Undo on the line, then what the live stream says changed. */
async function undo(tables: string[]) {
  fireEvent.click(await screen.findByRole("button", { name: /^Undo/ }));
  await screen.findByText("Undone");
  act(() => {
    FakeEventSource.latest().emit("changed", { tables });
  });
}

it("changes a person's hours, with others on some days, and keeps their own dates", async () => {
  const known = hoursOf("Europe/Lisbon", "09:00", "12:00");
  const { sent, hours } = await open({
    hours: { ...known, hours: { ...known.hours, dates: DATES } },
    hours_said_on: "2026-11-03",
  });
  expect(hours.getByText("Mon to Fri, 09:00 to 12:00")).toBeInTheDocument();
  expect(hours.getByText("Lisbon time. You said so, 03/11/26")).toBeInTheDocument();

  fireEvent.click(hours.getByRole("button", { name: `Change when Marta can be reached` }));
  const form = within(hours.getByRole("form", { name: REACHED }));
  fireEvent.click(form.getByRole("button", { name: "Friday" }));
  fireEvent.click(form.getByRole("button", { name: "Change their time zone" }));
  fireEvent.change(form.getByRole("combobox", { name: "Their time zone" }), {
    target: { value: "Europe/Paris" },
  });
  fireEvent.click(form.getByRole("button", { name: "Other hours on some days" }));
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  // Their days are still missing
  expect(await form.findByRole("alert")).toHaveTextContent("at least one day");
  expect(sent).toEqual([]);

  const other = within(form.getByRole("group", { name: "Other hours, 1 of 1" }));
  fireEvent.click(other.getByRole("button", { name: "Friday" }));
  fireEvent.change(other.getByLabelText("From"), { target: { value: "14:00" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));

  await hours.findByText("Mon to Thu, 09:00 to 12:00; Fri, 14:00 to 17:00");
  // Their clock is yours now, so the zone isn't named
  expect(hours.getByText("You said so, 27/12/26")).toBeInTheDocument();
  expect(hours.getByRole("button", { name: /^Change when/ })).toHaveFocus();
  const weekly = [
    ...[0, 1, 2, 3].map((day) => ({ day, starts: "09:00", ends: "12:00" })),
    { day: 4, starts: "14:00", ends: "17:00" },
  ];
  expect(sent).toEqual([["hours", { time_zone: "Europe/Paris", hours: { weekly, dates: DATES } }]]);
  await undo(["opening_hours"]);
  await hours.findByText("Lisbon time. You said so, 03/11/26");
});

it("takes the hours away with Any time", async () => {
  const { hours } = await open({ hours: hoursOf("Europe/Paris", "09:00", "12:00") });
  fireEvent.click(hours.getByRole("button", { name: /^Change when/ }));
  fireEvent.click(hours.getByRole("button", { name: "Any time" }));
  await waitFor(() => {
    expect(hours.queryByRole("form")).toBeNull();
  });
  expect(hours.getByText("Any time")).toBeInTheDocument();
});

it("says how each address is known, and only a claimed one can be confirmed", async () => {
  const email = { channel: "email", claimed_by: null } as const;
  await open({
    addresses: [
      { ...email, id: "a1", address: "marta@contoso.example", by_mail: true, said_on: null },
      { ...email, id: "a3", address: "marta@home.example", by_mail: false, said_on: "2026-10-20" },
      {
        id: "a2",
        channel: "phone",
        address: "+351 555 0142",
        claimed_by: "an email from Marta",
        by_mail: false,
        said_on: "2026-12-10",
      },
    ],
  });
  const addresses = within(screen.getByRole("region", { name: "Addresses" }));
  const line = (text: string) => addresses.getByText(text).closest(".line");
  expect(line("marta@contoso.example")).toHaveTextContent("You wrote to it");
  expect(line("marta@home.example")).toHaveTextContent("You confirmed it, 20/10/26");
  expect(line("+351 555 0142")).toHaveTextContent("An email from Marta says so, 10/12/26");
  expect(addresses.getAllByRole("button", { name: /^(Confirm|Delete)/ })).toHaveLength(2);

  fireEvent.click(addresses.getByRole("button", { name: "Confirm: +351 555 0142" }));
  await waitFor(() => {
    expect(line("+351 555 0142")).toHaveTextContent("You confirmed it");
  });
});
