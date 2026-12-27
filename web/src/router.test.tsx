import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MENU_ID } from "@/shell/menu";
import { renderAt as render } from "@/test/app";
import { dayView } from "@/test/day";
import { fakeEventSource, serve } from "@/test/fakes";

const renderAt = (path: string) => render(path).router;

const SIGNED_OUT = {
  "GET /api/session": () => Response.json({ error: "signed_out" }, { status: 401 }),
};
const CEREMONY = () =>
  Response.json({ challenge_id: "c1", options: { challenge: "AQID", rpId: "jess.test" } });

// The device's passkeys: `navigator.credentials`, which jsdom lacks
function device(credentials: Partial<CredentialsContainer>) {
  Object.defineProperty(navigator, "credentials", { configurable: true, value: credentials });
}

const ASSERTION = {
  id: "AQ",
  rawId: new Uint8Array([1]).buffer,
  type: "public-key",
  authenticatorAttachment: "platform",
  getClientExtensionResults: () => ({}),
  response: {
    clientDataJSON: new Uint8Array([2]).buffer,
    authenticatorData: new Uint8Array([3]).buffer,
    signature: new Uint8Array([4]).buffer,
    userHandle: null,
  },
};

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the app", () => {
  it("opens on the first screen there is, and lists only the screens that exist", async () => {
    serve({
      "GET /api/session": () => Response.json({ id: "s1" }),
      "GET /api/decisions": () => Response.json({ today: [], this_week: [], no_rush: [] }),
      "GET /api/days/*": () => Response.json(dayView()),
    });
    const router = renderAt("/");

    expect(
      await screen.findByRole("heading", { name: "Nothing planned today" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/today");
    // A closed popover has no name to find it by
    const menu = [...document.querySelectorAll(`#${MENU_ID} a`)].map((link) => link.textContent);
    expect(menu).toEqual(["Chats", "Automations", "Brain", "Activity", "Settings"]);
    const tabs = screen.getAllByRole("navigation", { name: "Screens" });
    expect(tabs.map((nav) => [...nav.querySelectorAll("a")].map((a) => a.textContent))).toEqual([
      ["Today", "Inbox", "Week", "Projects"],
      ["Today", "Inbox", "Week", "Projects"],
    ]);
  });

  it("shows the not-found screen at an unknown address", async () => {
    serve({ "GET /api/session": () => Response.json({ id: "s1" }) });
    renderAt("/no/such/page");
    expect(await screen.findByRole("heading", { name: "Nothing here" })).toBeInTheDocument();
    expect(screen.getByRole("link")).toHaveAttribute("href", "/");
  });
});

describe("signing in", () => {
  it("comes first without a session, then goes on to the address asked for", async () => {
    serve({
      ...SIGNED_OUT,
      "POST /api/sign-in/options": CEREMONY,
      "POST /api/sign-in": () => Response.json({}),
    });
    device({ get: vi.fn(() => Promise.resolve(ASSERTION as unknown as Credential)) });
    const router = renderAt("/no/such/page?from=mail#top");

    fireEvent.click(await screen.findByRole("button", { name: "Use your passkey" }));

    expect(await screen.findByRole("heading", { name: "Nothing here" })).toBeInTheDocument();
    expect(router.state.location.href).toBe("/no/such/page?from=mail#top");
  });

  it("says it didn't work when the device gives no passkey", async () => {
    serve({ ...SIGNED_OUT, "POST /api/sign-in/options": CEREMONY });
    device({ get: vi.fn(() => Promise.reject(new DOMException("Cancelled", "NotAllowedError"))) });
    renderAt("/");

    fireEvent.click(await screen.findByRole("button", { name: "Use your passkey" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("no passkey was given");
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("takes a code from the server, and says when five wrong ones locked it", async () => {
    serve({
      ...SIGNED_OUT,
      "POST /api/setup/options": () =>
        Response.json({
          challenge_id: "c1",
          options: { challenge: "AQID", user: { id: "amVzcw", name: "jess", displayName: "Jess" } },
        }),
      "POST /api/setup": () => Response.json({ error: "setup_code_locked" }, { status: 400 }),
    });
    device({
      create: vi.fn(() =>
        Promise.resolve({
          ...ASSERTION,
          response: {
            clientDataJSON: new ArrayBuffer(1),
            attestationObject: new ArrayBuffer(1),
            getTransports: () => ["internal"],
          },
        } as unknown as Credential),
      ),
    });
    renderAt("/");

    fireEvent.click(await screen.findByRole("button", { name: "Use a code" }));
    const field = await screen.findByRole("textbox", { name: "Setup code" });
    expect(field).toHaveFocus();
    fireEvent.change(field, { target: { value: "4F7K-29QM" } });
    fireEvent.submit(field);

    expect(await screen.findByRole("alert")).toHaveTextContent("Five wrong codes");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("button", { name: "Use your passkey" })).toHaveFocus();
  });
});
