import { Link } from "@tanstack/react-router";

export function NotFoundPage() {
  return (
    <main className="grid min-h-dvh place-content-center justify-items-center gap-4 p-8 text-center">
      <h1>Nothing here</h1>
      <p className="text-ink-muted">This address isn't part of Jess.</p>
      <Link to="/" className="text-accent-ink underline decoration-accent decoration-2">
        Go to the start
      </Link>
    </main>
  );
}
