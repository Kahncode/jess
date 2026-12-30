// The Settings frame (setup-settings.js): on a computer, the list of pages beside the one open, the first by default;
// on a phone, the list, then a page with Back. Pages come from src/screens.ts, SETTINGS_PAGES; its routes
// (settings-routes.tsx) exist only once one does.

import { Link } from "@tanstack/react-router";

import { Icon } from "@/components/icon";
import type { SettingsPage } from "@/shell/registry";

function Nav({ pages, open }: { pages: readonly SettingsPage[]; open: SettingsPage }) {
  return (
    <nav className="settings-nav" aria-label="Settings">
      <h1>Settings</h1>
      {pages.map((page) => (
        <Link
          key={page.id}
          to="/settings/$page"
          params={{ page: page.id }}
          aria-current={page === open ? "page" : undefined}
        >
          {page.title}
        </Link>
      ))}
    </nav>
  );
}

/** The phone's list: each page with its line, then Settings shows the page. */
function PhoneList({ pages }: { pages: readonly SettingsPage[] }) {
  return (
    <div className="settings-list">
      <h1>Settings</h1>
      <div className="lines">
        {pages.map((page) => (
          <Link
            key={page.id}
            className="line link-line"
            to="/settings/$page"
            params={{ page: page.id }}
          >
            <span>
              {page.title}
              <br />
              <span className="small muted">{page.about}</span>
            </span>
            <Icon name="right" />
          </Link>
        ))}
      </div>
    </div>
  );
}

/** `chosen`: the page of the address; none at /settings, where a computer shows the first and a phone the list. */
export function SettingsFrame({
  pages,
  chosen,
}: {
  pages: readonly SettingsPage[];
  chosen?: SettingsPage | undefined;
}) {
  const open = chosen ?? pages[0];
  if (!open) return null;
  const Page = open.component;
  const listed = pages.filter((page) => !page.under);
  const entry = listed.find((page) => page.id === open.under) ?? open;
  return (
    <div className="settings" data-chosen={chosen ? "page" : "list"}>
      <Nav pages={listed} open={entry} />
      <PhoneList pages={listed} />
      <div className="settings-body">
        <div className="phone-head">
          <Link className="back" to="/settings">
            <Icon name="left" />
            Settings
          </Link>
          <h1>{entry.title}</h1>
        </div>
        <Page />
      </div>
    </div>
  );
}
