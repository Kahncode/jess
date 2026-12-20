import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { loadInbox, queuedAnswers } from "@/lib/offline";
import { renderAt } from "@/test/app";
import { fakeJess, setOnline } from "@/test/fake-jess";
import { FakeEventSource } from "@/test/fakes";
import { DENTIST, inboxTests, LISBON, RENT, saved, tap } from "@/test/inbox";

inboxTests();

describe("the Inbox, when Jess can't take answers", () => {
  it("keeps answers given offline, also with the app closed, and sends each once when back", async () => {
    const jess = fakeJess([DENTIST, LISBON, RENT]);
    const first = renderAt("/inbox");
    await screen.findByRole("button", { name: /^Thursday/ });
    jess.state.offline = true;
    act(() => {
      setOnline(false);
    });
    expect(await screen.findByText(/You're offline\. This is from/)).toBeInTheDocument();

    tap(/^Thursday/);
    expect(await saved("Thursday")).toBeInTheDocument();
    tap(/Plan in Lisbon time/);
    expect(await saved("Plan in Lisbon time")).toBeInTheDocument();
    tap("Undo");
    expect(await screen.findByRole("button", { name: /Plan in Lisbon time/ })).toBeInTheDocument();
    first.unmount();

    // Opened again, still offline: the Inbox last seen, less what waits to go
    renderAt("/inbox");
    expect(await screen.findByText(/You're offline/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Plan in Lisbon time/ })).toBeInTheDocument();
    expect(screen.queryByText("Which time for the dentist?")).toBeNull();

    jess.state.offline = false;
    act(() => {
      setOnline(true);
    });
    await waitFor(() => {
      expect(jess.state.posted.map((post) => post.id)).toEqual(["dentist"]);
    });
    expect(await queuedAnswers()).toEqual([]);
  });

  it("brings a card back with why when Jess refuses an answer given offline", async () => {
    const changed = {
      ...LISBON,
      version: 2,
      payload: { ...LISBON.payload, title: "Lisbon from Monday?" },
    };
    const jess = fakeJess([DENTIST, LISBON]);
    renderAt("/inbox");
    await screen.findByRole("button", { name: /^Thursday/ });
    act(() => {
      setOnline(false);
    });
    tap(/^Thursday/);
    await saved("Thursday");
    tap(/Plan in Lisbon time/);
    await saved("Plan in Lisbon time");

    // Meanwhile the dentist's card expired, and the Lisbon one changed
    jess.state.open = [changed];
    jess.state.refuse = {
      dentist: { reason: "expired", current: { ...DENTIST, state: "expired" } },
      lisbon: { reason: "changed", current: changed },
    };
    act(() => {
      setOnline(true);
    });

    fireEvent.click(await screen.findByRole("button", { name: /Lisbon from Monday/ }));
    tap(/^Which time for the dentist/);
    expect(await screen.findByRole("alert")).toHaveTextContent("This expired before your answer");
    tap(/Lisbon from Monday/);
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed before your answer");
    tap(/Keep home time/);
    await waitFor(() => {
      expect(jess.state.posted.at(-1)?.body.version).toBe(2);
    });
  });

  it("keeps answers while Jess is updating, and sends them once it is back", async () => {
    const jess = fakeJess([DENTIST, LISBON]);
    jess.state.updating = true;
    renderAt("/inbox");

    await screen.findByRole("button", { name: /^Thursday/ });
    tap(/^Thursday/);
    expect(await saved("Thursday")).toBeInTheDocument();
    expect(await screen.findByText(/I'm updating\. You can read everything/)).toHaveTextContent(
      "in about 2 min",
    );
    jess.state.updating = false;
    act(() => {
      FakeEventSource.latest().emit("ready");
    });

    await waitFor(() => {
      expect(jess.state.posted.map((post) => post.id)).toEqual(["dentist"]);
    });
  });

  it("leaves no card or queued answer on the device once the session ended", async () => {
    const jess = fakeJess([DENTIST, LISBON]);
    const { router } = renderAt("/inbox");
    await screen.findByRole("button", { name: /^Thursday/ });
    act(() => {
      setOnline(false);
    });
    tap(/^Thursday/);
    await saved("Thursday");
    expect(await queuedAnswers()).toHaveLength(1);

    // Signed out on another device: the live stream is refused, and so is the session
    jess.state.signedOut = true;
    act(() => {
      FakeEventSource.latest().refuse();
    });

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(await queuedAnswers()).toEqual([]);
    expect(await loadInbox()).toBeUndefined();
    expect(screen.queryByText(/dentist/)).toBeNull();
  });
});
