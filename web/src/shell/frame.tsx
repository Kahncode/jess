// The app's frame (shell.js): on a computer, the header with the wordmark, the tabs and the android; on a phone, a top
// bar and the tabs at the bottom. Jess's menu, the read-only state of an update, the undo line, and around every screen:
// the live stream, the formatter, the shortcuts, the user's theme, the cards of what a release added. Screens plug in
// through src/screens.ts; the onboarding has the page to itself.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Outlet, useLocation, useRouter } from "@tanstack/react-router";
import { type MouseEvent, useCallback, useEffect, useMemo, useState } from "react";

import { Icon } from "@/components/icon";
import { Header, MenuButton, PhoneNav, type Tab } from "@/components/nav";
import { Formatter, formatLocale } from "@/lib/format";
import { usePhone } from "@/lib/phone";
import { fetchSignedIn } from "@/lib/session";
import { useAssistant } from "@/lib/theme";
import type { Told } from "@/lib/told";
import { useUpdating } from "@/lib/updating";
import { useSetupNews } from "@/routes/setup/news";
import { NAVIGATION, useTabCounts } from "@/screens";
import { AddPanel } from "@/shell/adding/panel";
import { AddingProvider } from "@/shell/adding/provider";
import { AnswersProvider } from "@/shell/answers";
import { ChatsProvider } from "@/shell/chats";
import { useDeviceNameReport, useDeviceReport, useDeviceZone, useKeepHere } from "@/shell/device";
import { FormatContext } from "@/shell/format";
import { resolveKeys } from "@/shell/keys";
import { AskBar } from "@/shell/jess-bar";
import { useInFront } from "@/shell/in-front";
import { ReadingBar } from "@/shell/listen";
import { connectLive } from "@/shell/live";
import { JessMenu, MENU_ID } from "@/shell/menu";
import { currentEntry } from "@/shell/navigation";
import { NoticeDock } from "@/shell/notices";
import { settingsQuery } from "@/shell/queries";
import { ShortcutProvider } from "@/shell/shortcuts";
import { SpendMeter } from "@/shell/spend-meter";
import { useSignedOut } from "@/shell/signed-out";
import { ThemePreview } from "@/shell/theme-preview";
import { useTheme } from "@/shell/use-theme";
import { UndoProvider } from "@/shell/undo";

const TABS: Tab[] = NAVIGATION.tabs.map((entry) => ({
  label: entry.label,
  href: entry.to,
  icon: entry.icon,
}));

/**
 * The live stream, while the frame is shown. When it is refused, the app checks it is still signed in. Returns the
 * notifications it brought to show here, until they are closed.
 */
function useLive(signedOut: () => void) {
  const queryClient = useQueryClient();
  const [notices, setNotices] = useState<readonly Told[]>([]);
  useEffect(
    () =>
      connectLive(queryClient, {
        onRefused: () => {
          void fetchSignedIn().then((signedIn) => {
            if (!signedIn) signedOut();
          });
        },
        // Sent again after a cut, it is shown once
        onNotice: (told) => {
          setNotices((now) => [...now.filter((each) => each.id !== told.id), told]);
        },
      }),
    [queryClient, signedOut],
  );
  const close = useCallback((closed: readonly Told[]) => {
    setNotices((now) => now.filter((each) => !closed.includes(each)));
  }, []);
  return { notices, close };
}

/** The tabs and the meter are plain links: within the app, the router follows them without loading the page again. */
function useFollowLinks() {
  const router = useRouter();
  return (event: MouseEvent) => {
    const link = (event.target as Element).closest<HTMLAnchorElement>(
      ".tabs a, .phone-nav a, .spend",
    );
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    void router.navigate({ to: link.getAttribute("href") ?? "/" });
  };
}

/** The frame itself, inside what every screen shares. `keysShown`: keys on buttons, else hidden. */
function Frame({ keysShown, live }: { keysShown: boolean; live: ReturnType<typeof useLive> }) {
  const pathname = useLocation({ select: (location) => location.pathname });
  const updating = useUpdating();
  const follow = useFollowLinks();
  const counts = useTabCounts();
  const tabs = TABS.map((tab) => ({ ...tab, count: counts[tab.href] }));
  const current = currentEntry(NAVIGATION, pathname)?.label ?? "";
  const { name } = useAssistant();
  const phone = usePhone();
  // On a phone, a chat has its own field in the bar's place
  const inChat = useLocation({
    select: ({ pathname: at, search }) => at === "/chats" && "open" in search,
  });
  // The onboarding has the page to itself
  if (pathname === "/setup" || pathname.startsWith("/setup/"))
    return (
      <>
        <ReadingBar />
        <Outlet />
        <ThemePreview />
      </>
    );
  return (
    <div className="frame" data-keys={keysShown ? undefined : "hidden"} onClick={follow}>
      <Header
        tabs={tabs}
        current={current}
        menu={MENU_ID}
        bar={phone ? undefined : <AskBar />}
        spend={<SpendMeter />}
      />
      <div className="phone-bar">
        <span className="wordmark grow">{name}</span>
        <SpendMeter />
        <MenuButton size={48} menu={MENU_ID} />
      </div>
      <JessMenu groups={NAVIGATION.menu} />
      {updating && (
        <div className="warning updating" role="status">
          <Icon name="pause" />
          <span>I&apos;m updating, back shortly. Until then, nothing can change.</span>
        </div>
      )}
      <ReadingBar />
      <main className="frame-body">
        <Outlet />
      </main>
      {phone && !inChat && (
        <div className="phone-ask">
          <AskBar />
        </div>
      )}
      {tabs.length > 0 && <PhoneNav tabs={tabs} current={current} />}
      <AddPanel />
      <NoticeDock notices={live.notices} close={live.close} />
      <ThemePreview />
    </div>
  );
}

export function AppFrame() {
  const { data: settings } = useQuery(settingsQuery);
  const signedOut = useSignedOut();
  const live = useLive(signedOut);
  useInFront();
  useKeepHere();
  useDeviceReport(settings);
  useDeviceNameReport();
  useTheme(settings);
  useSetupNews();

  const region = settings?.region_override;
  const zone = useDeviceZone();
  const format = useMemo(() => new Formatter(formatLocale(region), zone), [region, zone]);
  const shortcuts = settings?.shortcuts;
  const keys = useMemo(() => resolveKeys(shortcuts ?? {}), [shortcuts]);

  return (
    <FormatContext value={format}>
      <ShortcutProvider keys={keys}>
        <UndoProvider>
          <AnswersProvider onSignedOut={signedOut}>
            <ChatsProvider>
              <AddingProvider onSignedOut={signedOut}>
                <Frame keysShown={settings?.keys_shown ?? true} live={live} />
              </AddingProvider>
            </ChatsProvider>
          </AnswersProvider>
        </UndoProvider>
      </ShortcutProvider>
    </FormatContext>
  );
}
