// The Brain (features §16, jess-brain.js): every page Jess knows from, in a tree beside the one open. What you type on
// top finds files; Enter asks for an answer. On a phone the open page takes the place of the tree.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { usePhone } from "@/lib/phone";
import { learnedOf } from "@/routes/library/data";
import { LearnedPane } from "@/routes/library/pane";
import { NewPage } from "./create";
import { brainQuery } from "./data";
import { PagePane } from "./page";
import { SearchPane } from "./search";
import { Tree } from "./tree";
import { useSearch } from "./use-search";

/** The address of a page not made yet. A page's own ends with `.md`. */
const NEW = "new";

type Search = ReturnType<typeof useSearch>;

function Top({ search, onNew }: { search: Search; onNew: () => void }) {
  return (
    <div className="screen-top">
      <h1>Brain</h1>
      <form
        className="field brain-search"
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          search.ask();
        }}
      >
        <Icon name="search" />
        <input
          type="search"
          aria-label="Ask or search"
          placeholder="Ask, or search every file"
          enterKeyHint="search"
          autoComplete="off"
          maxLength={500}
          value={search.text}
          onChange={(event) => {
            search.type(event.target.value);
          }}
        />
      </form>
      <span className="grow" />
      <Button action="add" onClick={onNew}>
        New page
      </Button>
    </div>
  );
}

/** A page of the brain, or that of a skill or a script. */
function Opened({ path, onOpen }: { path: string; onOpen: (path: string) => void }) {
  const learned = learnedOf(path);
  return learned ? <LearnedPane {...learned} /> : <PagePane path={path} onOpen={onOpen} />;
}

/** What is open: null on a phone's list, where nothing is until you pick it. */
function useOpened(open: string | undefined) {
  const phone = usePhone();
  const { data: brain, error } = useQuery(brainQuery);
  return { brain, error, shown: open ?? (phone ? null : (brain?.core_facts ?? null)) };
}

export function BrainScreen({ open }: { open?: string | undefined }) {
  const navigate = useNavigate();
  const search = useSearch();
  const { brain, error, shown } = useOpened(open);
  const show = (path: string | null, replace = false) => {
    search.type("");
    void navigate({ to: "/brain", search: path ? { open: path } : {}, replace });
  };
  const back = () => {
    show(null);
  };
  const state = search.text.trim() ? "search" : open ? "entry" : "list";
  return (
    <div className="screen">
      <Top
        search={search}
        onNew={() => {
          show(NEW);
        }}
      />
      <div className="panes brain" data-open={state}>
        <nav className="pane-list tree" aria-label="Files">
          {error && !brain && <Warning>I can&apos;t read the brain&apos;s files.</Warning>}
          {brain && <Tree brain={brain} open={state === "search" ? null : shown} onOpen={show} />}
        </nav>
        <div className="pane">
          <button type="button" className="link back" onClick={back}>
            <Icon name="left" />
            All files
          </button>
          {state === "search" && <SearchPane search={search} onOpen={show} />}
          {/* Only hidden by a search, so what you are writing there stays */}
          <section hidden={state === "search"}>
            {shown === NEW ? (
              <NewPage onMade={show} onClose={back} />
            ) : (
              shown && <Opened key={shown} path={shown} onOpen={show} />
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
