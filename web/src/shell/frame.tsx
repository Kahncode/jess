// The app's frame (shell.js): on a computer, the header with the wordmark, the tabs and the android; on a phone, a top
// bar and the tabs at the bottom. Jess's menu, the read-only state of an update, the undo line, and around every screen:
// the live stream, the formatter, the shortcuts. Screens plug in through src/screens.ts.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Outlet, useLocation, useRouter } from "@tanstack/react-router";
import { type MouseEvent, useEffect, useMemo } from "react";

import { Icon } from "@/components/icon";
import { Header, MenuButton, PhoneNav, type Tab } from "@/components/nav";
import { Formatter, formatLocale } from "@/lib/format";
import { fetchSignedIn, SESSION_QUERY_KEY } from "@/lib/session";
import { useUpdating } from "@/lib/updating";
import { NAVIGATION } from "@/screens";
import { useDeviceReport } from "@/shell/device";
import { FormatContext } from "@/shell/format";
import { resolveKeys } from "@/shell/keys";
import { connectLive } from "@/shell/live";
import { JessMenu, MENU_ID } from "@/shell/menu";
import { currentEntry } from "@/shell/navigation";
import { settingsQuery } from "@/shell/queries";
import { ShortcutProvider } from "@/shell/shortcuts";
import { UndoProvider } from "@/shell/undo";

const TABS: Tab[] = NAVIGATION.tabs.map((entry) => ({
  label: entry.label,
  href: entry.to,
  icon: entry.icon,
}));

/** The live stream, while the frame is shown. When it is refused, the app checks it is still signed in. */
function useLive() {
  const queryClient = useQueryClient();
  const router = useRouter();
  useEffect(
    () =>
      connectLive(queryClient, {
        onRefused: () => {
          void fetchSignedIn().then((signedIn) => {
            if (signedIn) return;
            queryClient.setQueryData(SESSION_QUERY_KEY, false);
            void router.navigate({ to: "/sign-in", search: { next: router.state.location.href } });
          });
        },
      }),
    [queryClient, router],
  );
}

/** The tabs are plain links: within the app, the router follows them without loading the page again. */
function useFollowLinks() {
  const router = useRouter();
  return (event: MouseEvent) => {
    const link = (event.target as Element).closest<HTMLAnchorElement>(".tabs a, .phone-nav a");
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    void router.navigate({ to: link.getAttribute("href") ?? "/" });
  };
}

export function AppFrame() {
  const { data: settings } = useQuery(settingsQuery);
  const pathname = useLocation({ select: (location) => location.pathname });
  const updating = useUpdating();
  const follow = useFollowLinks();
  useLive();
  useDeviceReport(settings);

  const region = settings?.region_override;
  const format = useMemo(() => new Formatter(formatLocale(region)), [region]);
  const shortcuts = settings?.shortcuts;
  const keys = useMemo(() => resolveKeys(shortcuts ?? {}), [shortcuts]);
  const current = currentEntry(NAVIGATION, pathname)?.label ?? "";

  return (
    <FormatContext value={format}>
      <ShortcutProvider keys={keys}>
        <UndoProvider>
          <div className="frame" onClick={follow}>
            <Header tabs={TABS} current={current} menu={MENU_ID} />
            <div className="phone-bar">
              <span className="wordmark grow">jess</span>
              <MenuButton size={48} menu={MENU_ID} />
            </div>
            <JessMenu groups={NAVIGATION.menu} />
            {updating && (
              <div className="warning updating" role="status">
                <Icon name="pause" />
                <span>I&apos;m updating, back shortly. Until then, nothing can change.</span>
              </div>
            )}
            <main className="frame-body">
              <Outlet />
            </main>
            {TABS.length > 0 && <PhoneNav tabs={TABS} current={current} />}
          </div>
        </UndoProvider>
      </ShortcutProvider>
    </FormatContext>
  );
}
