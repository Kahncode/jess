import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createAppRouter } from "@/router";

// The API's answers, by "METHOD path"; anything else is a 404
function serve(answers: Record<string, () => Response>) {
  const fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = input instanceof Request ? input.url : input.toString();
    const answer = answers[`${init?.method ?? "GET"} ${url}`];
    return Promise.resolve(answer ? answer() : new Response(null, { status: 404 }));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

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

function renderAt(path: string) {
  // One client, as main.tsx has: the router's session check reads what signing in wrote
  const queryClient = new QueryClient();
  const router = createAppRouter(queryClient, createMemoryHistory({ initialEntries: [path] }));
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the app", () => {
  it("shows the wordmark and the API's readiness at /", async () => {
    serve({
      "GET /api/session": () => Response.json({ id: "s1" }),
      "GET /ready": () => Response.json({ database: "ok", worker: "ok" }),
    });
    renderAt("/");
    expect(await screen.findByText("jess")).toBeInTheDocument();
    expect(await screen.findByText("Ready.")).toBeInTheDocument();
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
