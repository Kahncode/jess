// Projects (plan-projects.js): the views, the list by project with its filters, and the open item beside it. On a
// phone, Views and Filter sit above the list, and the open item replaces it.

import { useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { usePhone } from "@/lib/phone";
import { useItemOnScreen } from "@/shell/chats-context";
import { Adding } from "./adding";
import { Filters } from "./filters";
import { ProjectList } from "./list";
import { ItemPage } from "./page/page";
import { filterCount, narrowed, type ProjectsSearch } from "./search";
import { type Projects, useProjects } from "./use-projects";
import { ViewSwitch } from "./view-switch";
import { PhoneViews, Views } from "./views";

function Empty({
  projects,
  search,
  onAdd,
}: {
  projects: Projects;
  search: ProjectsSearch;
  onAdd: () => void;
}) {
  if (!projects.query.data) return null;
  if (!projects.items.length)
    return (
      <div className="p-empty">
        <h2>No projects yet</h2>
        <p className="muted">A task can also stand on its own.</p>
        <Button action="add" onClick={onAdd}>
          Add
        </Button>
      </div>
    );
  if (projects.arranged.groups.length || projects.arranged.goals.length) return null;
  const filtered = narrowed(search) || projects.space !== null;
  return (
    <div className="p-empty">
      <h2>{filtered ? "Nothing matches these filters" : "Nothing open"}</h2>
      {filtered && (
        <Button action="close" onClick={projects.clear}>
          Clear the filters
        </Button>
      )}
    </div>
  );
}

function PhoneBar({
  projects,
  search,
  filtersShown,
  onFilters,
}: {
  projects: Projects;
  search: ProjectsSearch;
  filtersShown: boolean;
  onFilters: () => void;
}) {
  const count = filterCount(search, projects.space);
  return (
    <div className="p-phone">
      <PhoneViews view={search.view ?? "all"} onView={projects.setView} />
      <button
        type="button"
        className={count ? "btn sm p-on" : "btn sm"}
        aria-expanded={filtersShown}
        onClick={onFilters}
      >
        <Icon name="filter" />
        {count ? `${String(count)} ${count === 1 ? "filter" : "filters"}` : "Filter"}
      </button>
    </div>
  );
}

function Columns() {
  return (
    <div className="p-row p-columns small muted" aria-hidden="true">
      <span />
      <span>Task</span>
      <span>Who</span>
      <span>When</span>
      <span>Due</span>
      <span>Takes</span>
    </div>
  );
}

/** Views and filters: beside and above the list on a computer, behind two buttons on a phone. */
function Controls({ projects, search }: { projects: Projects; search: ProjectsSearch }) {
  const [shown, setShown] = useState(false);
  return (
    <>
      <PhoneBar
        projects={projects}
        search={search}
        filtersShown={shown}
        onFilters={() => {
          setShown(!shown);
        }}
      />
      <Filters
        search={search}
        space={projects.space}
        items={projects.items}
        onFilter={projects.filter}
        shown={shown}
      />
    </>
  );
}

function ListPane({ projects, search }: { projects: Projects; search: ProjectsSearch }) {
  const [adding, setAdding] = useState(false);
  const fresh = Boolean(projects.query.data) && !projects.items.length;
  const add = () => {
    setAdding(true);
  };
  return (
    <div className="p-scroller p-listpane">
      <div className="p-titlebar">
        <h1 className="grow">Projects</h1>
        <Button action="add" small onClick={add}>
          Add
        </Button>
        <ViewSwitch view="list" search={search} />
      </div>
      {adding && (
        <Adding
          items={projects.items}
          project={search.project}
          space={projects.space}
          onClose={() => {
            setAdding(false);
          }}
        />
      )}
      {!fresh && <Controls projects={projects} search={search} />}
      {projects.finish.failed && <Warning>{projects.finish.failed}</Warning>}
      {projects.arranged.order.length > 0 && <Columns />}
      <ProjectList
        arranged={projects.arranged}
        shown={projects.shown?.id}
        ticked={projects.ticked}
        actions={projects.actions}
      />
      <Empty projects={projects} search={search} onAdd={add} />
    </div>
  );
}

export function ProjectsScreen({ search }: { search: ProjectsSearch }) {
  const projects = useProjects(search);
  const { shown } = projects;
  const fresh = Boolean(projects.query.data) && !projects.items.length;
  // On a phone, the list alone until one is opened
  const phone = usePhone();
  useItemOnScreen(phone && !projects.opened ? null : shown?.id);
  return (
    <div className="p-split three" data-open={projects.opened ? "item" : "list"}>
      <Views
        view={search.view ?? "all"}
        counts={fresh ? null : projects.arranged.counts}
        onView={projects.setView}
      />
      <ListPane projects={projects} search={search} />
      <div className="p-scroller p-pane">
        <button type="button" className="small p-crumb p-back" onClick={projects.back}>
          <Icon name="left" />
          Projects
        </button>
        {shown && (
          <ItemPage
            id={shown.id}
            mode="pane"
            finish={projects.finish}
            onOpen={(id) => {
              projects.actions.onOpen(id);
            }}
            onBack={projects.back}
          />
        )}
      </div>
    </div>
  );
}
