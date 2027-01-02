// What blocks an item and what it blocks (plan-item-1-blocked.js, features §3, D220): links to the other items with
// their state, near the end of its page. Edit, or the More menu, opens adding and removing; each is saved at once, with
// its Undo.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";

import { ApiError, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { type Detail, type Item, itemsQuery } from "../data";
import { OPEN } from "../search";
import { linkedWords } from "../words";
import { useItemWrites } from "../writes";
import type { More } from "./more";

type LinkOut = Detail["links"][number];
type Ref = Schemas["ItemRef"];

const SHOWN = 6;
const FAILED = "That didn't go through. Try again.";

interface Side {
  /** Whether the other items block this one, or wait for it. */
  blocks: boolean;
  /** After "Remove … from", and the name of its field. */
  name: string;
  add: string;
}
const BY: Side = { blocks: true, name: "blocked by", add: "Add what has to come first" };
const HOLDS: Side = { blocks: false, name: "blocks", add: "Add what has to wait" };

/** The links of one side, in the order they were made. */
const linksOf = (item: Detail, { blocks }: Side) =>
  item.links.filter((each) => each.kind === "blocks" && (each.direction === "from") === blocks);

/** Why a link was refused, in words: a loop names each item it goes through. */
function refusedWords(error: unknown, item: Detail, other: Item): string {
  const { code, body } = error instanceof ApiError ? error : { code: null, body: null };
  if (code === "blocks_what_is_in_it")
    return "One of these is in the other, so it can't wait for it.";
  const chain = (body as { chain?: Ref[] } | null)?.chain;
  if (code !== "blocks_loop" || !chain || chain.length < 2) return FAILED;
  const name = ({ id, title }: Ref) => (id === item.id ? "this one" : `"${title}"`);
  const [first = other, ...rest] = chain;
  const start = first.id === item.id ? "This one" : name(first);
  const waits = rest.map(name).join(", which waits for ");
  return `${start} already waits for ${waits}. They can't wait for each other.`;
}

function Row({ link, side, onRemove }: { link: LinkOut; side: Side; onRemove?: () => void }) {
  const format = useFormat();
  const { id, title } = link.item;
  return (
    <div className="p-line">
      <span className="grow">
        <Link className="link" to="/projects/$itemId" params={{ itemId: id }}>
          {title}
        </Link>
        <br />
        <span className="small muted num">{linkedWords(format, link.item)}</span>
      </span>
      {onRemove && (
        <Button
          action="delete"
          small
          aria-label={`Remove ${title} from ${side.name}`}
          onClick={onRemove}
        >
          Remove
        </Button>
      )}
    </div>
  );
}

/** Open items by a part of their name, each with what it is in. Enter takes the first. */
function Adding(props: {
  side: Side;
  /** Those it can't be: itself, and those linked already. */
  without: ReadonlySet<string>;
  field: React.RefObject<HTMLInputElement | null>;
  onAdd: (other: Item) => void;
}) {
  const { side, without, field, onAdd } = props;
  const { data: items = [] } = useQuery(itemsQuery(false));
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [typed, setTyped] = useState("");
  const words = typed.trim().toLowerCase();
  const found = words
    ? items
        .filter(({ id, status }) => OPEN.includes(status) && !without.has(id))
        .filter(({ title }) => title.toLowerCase().includes(words))
        .slice(0, SHOWN)
    : [];
  const where = ({ parent_id, space_id }: Item) =>
    (items.find(({ id }) => id === parent_id)?.title ?? "") ||
    spaces.find(({ id }) => id === space_id)?.name;
  const add = (other: Item) => {
    setTyped("");
    field.current?.focus();
    onAdd(other);
  };
  return (
    <div className="grid gap-1">
      <div className="field">
        <Icon name="search" />
        <input
          ref={field}
          aria-label={side.add}
          placeholder={side.add}
          maxLength={200}
          autoComplete="off"
          value={typed}
          onChange={(event) => {
            setTyped(event.target.value);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && found[0]) add(found[0]);
          }}
        />
      </div>
      {words && !found.length && <p className="small muted">Nothing open has that name.</p>}
      {found.map((each) => (
        <div key={each.id} className="p-line">
          <span className="grow">
            {each.title}
            <br />
            <span className="small muted">{where(each)}</span>
          </span>
          <Button
            action="add"
            small
            aria-label={`Add ${each.title}`}
            onClick={() => {
              add(each);
            }}
          >
            Add
          </Button>
        </div>
      ))}
    </div>
  );
}

/** One side being changed. */
function Editing({ item, side, focused }: { item: Detail; side: Side; focused: boolean }) {
  const writes = useItemWrites();
  const field = useRef<HTMLInputElement>(null);
  const [refused, setRefused] = useState<string | null>(null);
  const links = linksOf(item, side);
  const without = new Set([item.id, ...links.map((each) => each.item.id)]);
  useEffect(() => {
    if (focused) field.current?.focus();
  }, [focused]);
  const add = (other: Item) => {
    setRefused(null);
    const [from, to] = side.blocks ? [other.id, item.id] : [item.id, other.id];
    writes.block(from, to).catch((error: unknown) => {
      setRefused(refusedWords(error, item, other));
    });
  };
  const remove = (link: LinkOut) => {
    setRefused(null);
    field.current?.focus();
    writes.unblock(link.id).catch(() => {
      setRefused(FAILED);
    });
  };
  return (
    <>
      {links.map((link) => (
        <Row
          key={link.id}
          link={link}
          side={side}
          onRemove={() => {
            remove(link);
          }}
        />
      ))}
      {side.blocks && !links.length && <p className="muted">Nothing.</p>}
      <div className="grid gap-3">
        <Adding side={side} without={without} field={field} onAdd={add} />
        {refused && <Warning>{refused}</Warning>}
      </div>
    </>
  );
}

/** Why it isn't planned yet: what is open below, and what the things it is in wait for. */
function Held({ item }: { item: Detail }) {
  if (!OPEN.includes(item.status)) return null;
  const open = linksOf(item, BY).filter((each) => OPEN.includes(each.item.status)).length;
  return (
    <>
      {open > 0 && (
        <p className="small">
          Not planned before {open === 1 ? "the one" : `the ${String(open)}`} still open below.
        </p>
      )}
      {item.waits_above.map(({ above, blocker }) => (
        <p key={`${above.id} ${blocker.id}`} className="small">
          Not planned before{" "}
          <Link className="link" to="/projects/$itemId" params={{ itemId: blocker.id }}>
            {blocker.title}
          </Link>
          : &quot;{above.title}&quot;, which this is in, waits for it.
        </p>
      ))}
    </>
  );
}

export function BlockedPart({ item, more }: { item: Detail; more: More }) {
  const editing = more.panel === "blocked";
  const by = linksOf(item, BY);
  const holds = linksOf(item, HOLDS);
  const shown = by.length > 0 || holds.length > 0 || item.waits_above.length > 0;
  if (!shown && !editing) return null;
  return (
    <section className="p-section" aria-label="Blocked by">
      <div className="flex items-center gap-2">
        <h2 className="grow">Blocked by</h2>
        {item.status !== "dropped" && (
          <Button
            action={editing ? "confirm" : "edit"}
            small
            aria-label={editing ? undefined : "Edit what blocks it"}
            onClick={() => {
              more.setPanel(editing ? null : "blocked");
            }}
          >
            {editing ? "Done" : "Edit"}
          </Button>
        )}
      </div>
      {!editing && <Held item={item} />}
      {(editing || by.length > 0) && (
        <div>
          {editing ? (
            <Editing item={item} side={BY} focused />
          ) : (
            by.map((link) => <Row key={link.id} link={link} side={BY} />)
          )}
        </div>
      )}
      {(editing || holds.length > 0) && (
        <div role="group" aria-label="It blocks">
          <span className="label">It blocks</span>
          {editing ? (
            <Editing item={item} side={HOLDS} focused={false} />
          ) : (
            holds.map((link) => <Row key={link.id} link={link} side={HOLDS} />)
          )}
        </div>
      )}
    </section>
  );
}
