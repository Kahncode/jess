// Projects (plan-projects.js): the views, the list by project with its filters, and the open item beside it. On a
// phone, Views and Filter sit above the list, and the open item replaces it.

import { useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { usePhone } from "@/lib/phone";
import { AskedFor } from "@/routes/views/asked";
import { ViewBar } from "@/routes/views/bar";
import { isSet } from "@/routes/views/filter";
import { useItemOnScreen } from "@/shell/chats-context";
import { Adding } from "./adding";
import { ProjectList } from "./list";
import { ItemPage } from "./page/page";
import type { ProjectsSearch } from "./search";
import { type Projects, useProjects } from "./use-projects";
import { ViewSwitch } from "./view-switch";
import { PhoneViews, Views } from "./views";

function Empty({ projects, onAdd }: { projects: Projects; onAdd: () => void }) {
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
  const filtered = isSet(projects.view.filter);
  return (
    <div className="p-empty">
      <h2>{filtered ? "Nothing matches these filters" : "Nothing open"}</h2>
      {filtered && (
        <Button action="close" onClick={projects.view.clear}>
          Clear the filters
        </Button>
      )}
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

/** The name of the view open, or what Jess called the one you asked for. */
const titleOf = ({ view: { kept, called } }: Projects) => kept?.name ?? called ?? "Projects";

function ListPane({ projects }: { projects: Projects }) {
  const { view } = projects;
  const [adding, setAdding] = useState(false);
  const fresh = Boolean(projects.query.data) && !projects.items.length;
  const add = () => {
    setAdding(true);
  };
  return (
    <div className="p-scroller p-listpane">
      <div className="p-titlebar">
        <div className="min-w-0 flex-1">
          <h1>{titleOf(projects)}</h1>
          <AskedFor view={view} />
        </div>
        <Button action="add" small onClick={add}>
          Add
        </Button>
        <ViewSwitch view="list" search={projects.address} />
      </div>
      {adding && (
        <Adding
          items={projects.items}
          project={view.filter.project}
          space={view.filter.space ?? null}
          onClose={() => {
            setAdding(false);
          }}
        />
      )}
      {!fresh && (
        <ViewBar view={view} kind="list" items={projects.query.data}>
          <PhoneViews view={view} />
        </ViewBar>
      )}
      {projects.finish.failed && <Warning>{projects.finish.failed}</Warning>}
      {projects.arranged.order.length > 0 && <Columns />}
      <ProjectList
        arranged={projects.arranged}
        shown={projects.shown?.id}
        ticked={projects.ticked}
        actions={projects.actions}
      />
      <Empty projects={projects} onAdd={add} />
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
      <Views view={projects.view} counts={projects.query.data && !fresh ? projects.counts : null} />
      <ListPane projects={projects} />
      <div className="p-scroller p-pane">
        <button type="button" className="small p-crumb p-back" onClick={projects.back}>
          <Icon name="left" />
          {titleOf(projects)}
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
