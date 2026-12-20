// Where signing in goes on to: the address first asked for, and only an address of this site. Anything else, another
// site above all, goes to the start.

const HERE = "https://jess.invalid";

export function returnTo(next: unknown): string {
  if (typeof next !== "string" || !next.startsWith("/")) return "/";
  let url: URL;
  try {
    // Parsed as the browser would: "//elsewhere", "/\elsewhere" and tabs in the address all leave this site
    url = new URL(next, HERE);
  } catch {
    return "/";
  }
  if (url.origin !== HERE || url.pathname === "/sign-in") return "/";
  return url.pathname + url.search + url.hash;
}
