import { useState } from "react";
import { Command } from "@/components/command";

import { Button, LinkButton } from "@/components/button";
import { CaptureReview } from "@/components/capture";
import { Message, ShowWork } from "@/components/chat";
import { ConfirmDialog } from "@/components/confirm";
import { ConnectionRow } from "@/components/connections";
import { type Item, ItemList, ItemRow, Travel } from "@/components/item";
import { Empty, Header, Logo, PhoneNav } from "@/components/nav";
import { Notification } from "@/components/notification";
import { PencilImage } from "@/components/pencil-image";
import { Segmented } from "@/components/segmented";
import { StopControls } from "@/components/stop";
import { Chip, Line, Lines, Meter, Warning } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { TimelineGraph } from "@/components/timeline";
import { Week } from "@/components/week";
import { CAPTURED, CONNECTIONS, DAY, STEPS, TABS, WEEK } from "@/gallery/data";
import { Part } from "@/gallery/frame";
import { toggle } from "@/gallery/state";

const ignore = () => undefined;

/** The header, the phone's navigation, the logo and an empty screen. */
export function Frames() {
  const [tab, setTab] = useState("Today");
  return (
    <>
      <Part name="Header: the current tab is underlined in pencil">
        <div className="overflow-hidden rounded border border-line">
          <Header tabs={TABS} current={tab} onMenu={ignore} />
        </div>
        <Segmented
          label="Current tab"
          segments={TABS.map((t) => ({
            id: t.label,
            label: t.label,
            note: t.label === "Week" ? "3 of 12" : undefined,
          }))}
          value={tab}
          onChange={setTab}
        />
      </Part>
      <Part name="Phone navigation">
        <div className="max-w-[375px] overflow-hidden rounded border border-line">
          <PhoneNav tabs={TABS} current={tab} />
        </div>
      </Part>
      <Part name="Logo, and a pencil image">
        <div className="card">
          <div className="flex items-end gap-4">
            <Logo label="Jess" />
            <PencilImage name="logo" alt="Jess, drawn in pencil" size={72} />
            <span className="wordmark">jess</span>
          </div>
        </div>
      </Part>
      <Part name="Empty: nothing needs you">
        <div className="card">
          <Empty title="Nothing needs you." line="Next check-in at 18:00." />
        </div>
      </Part>
    </>
  );
}

/** Items, and the other parts of a day and a project. */
export function Lists() {
  const [items, setItems] = useState<Item[]>(DAY.slice(0, 3));
  return (
    <>
      <Part name="Item rows: the next open time is circled">
        <div className="card">
          <ItemList
            label="Tuesday"
            items={items}
            nextUp
            onToggle={(id) => {
              setItems(toggle(items, id));
            }}
          />
          <Travel time="12:10" text="Bike to lunch, 15 min" />
        </div>
      </Part>
      <Part name="Item rows, to read only: a copy seen offline">
        <div className="card">
          <div className="items" role="list" aria-label="To read only">
            {DAY.slice(0, 2).map((item) => (
              <ItemRow key={item.id} item={item} />
            ))}
          </div>
        </div>
      </Part>
      <Part name="Capture review: one card per dump">
        <CaptureReview
          title="4 things from your voice note"
          found={CAPTURED}
          question={{
            text: '"The thing for Saturday": is that the party or the market?',
            options: [
              { id: "party", label: "Party" },
              { id: "market", label: "Market" },
            ],
          }}
          onChange={ignore}
          onAnswer={ignore}
        />
      </Part>
      <Part name="Connections: a failure says what it stops">
        <div className="card">
          {CONNECTIONS.map((connection) => (
            <ConnectionRow key={connection.id} connection={connection} onReconnect={ignore} />
          ))}
        </div>
      </Part>
    </>
  );
}

/** Meters, notifications, statuses and the timeline. */
export function States() {
  const [space, setSpace] = useState("all");
  const [shown, setShown] = useState(true);
  return (
    <>
      <Part name="Budget meter">
        <div className="card">
          <Meter
            label="Models this month"
            value="€11.40 of €30"
            share={0.38}
            note="At this pace, about €23 by the end of the month"
          />
          <Meter
            label="This month"
            value="$20.40 of $20"
            share={1.02}
            reached
            note="The limit is reached."
          />
        </div>
      </Part>
      <Part name="Notification">
        <Notification title="Dentist: Tuesday or Thursday?" line="They hold both until 18:00." />
      </Part>
      <Part name="Space switcher, status and labels">
        <div className="card">
          <span>
            <Segmented
              label="Space"
              segments={[
                { id: "all", label: "All" },
                { id: "work", label: "Work" },
                { id: "personal", label: "Personal" },
              ]}
              value={space}
              onChange={setSpace}
            />
          </span>
          <div className="flex flex-wrap gap-2">
            <Chip status="done">Done</Chip>
            <Chip status="active">In progress</Chip>
            <Chip status="idle">Waiting on Contoso</Chip>
            <Chip status="failed">Failed</Chip>
            <Chip>Home</Chip>
          </div>
        </div>
      </Part>
      <Part name="Warning, a command to run, lines, square buttons, a switch and a link">
        <div className="card">
          <Warning>
            Five wrong codes, so that one no longer works. Run the command again for a new one.
          </Warning>
          <Command>jess setup-code</Command>
          <Lines>
            <Line
              main="Use your phone, or another device"
              note="Your browser shows a code to scan"
              end={
                <Button action="forward" small>
                  Use another
                </Button>
              }
            />
            <Line main="Security key" note="Added 02/12/26, never used" />
            <Line
              main="Home"
              end={
                <>
                  <span className="small muted num">6</span>
                  <Button action="edit" small square aria-label="Rename Home" />
                  <Button action="delete" small square aria-label="Remove Home" />
                </>
              }
            />
            <Line
              main="Show keys on buttons"
              note="On a computer only"
              end={<Switch label="Show keys on buttons" on={shown} onChange={setShown} />}
            />
          </Lines>
          <span>
            <LinkButton>Back</LinkButton>
          </span>
        </div>
      </Part>
      <Part name="Timeline graph">
        <div className="card">
          <TimelineGraph
            label="Boiler: get quotes, then compare and ask the landlord, then book"
            steps={STEPS}
          />
        </div>
      </Part>
    </>
  );
}

/** Stopping, and confirming what can't be undone. */
export function Stops() {
  return (
    <>
      <Part name="Stop, in three steps">
        <div className="card">
          <StopControls onPause={ignore} onStop={ignore} onFreeze={ignore} />
        </div>
      </Part>
      <Part name="Final confirmation">
        <FinalConfirmation />
      </Part>
    </>
  );
}

function FinalConfirmation() {
  const [open, setOpen] = useState(false);
  const close = () => {
    setOpen(false);
  };
  return (
    <div className="card">
      <div>
        <Button
          action="delete"
          variant="delete"
          onClick={() => {
            setOpen(true);
          }}
        >
          Remove the work calendar
        </Button>
      </div>
      <ConfirmDialog
        open={open}
        title="Remove the work calendar?"
        text="I'll forget its key and stop planning around it. Your events stay in Google."
        confirm="Remove"
        keep="Keep it"
        onConfirm={close}
        onClose={close}
      />
    </div>
  );
}

/** A chat, and the week. */
export function Reading() {
  const [open, setOpen] = useState("Draft the workshop");
  return (
    <>
      <Part name="Chat: yours on sunken paper, Jess's as plain text">
        <div className="grid gap-4">
          <Message from="you">
            Send Contoso the new quote, and mention the discount we gave last time.
          </Message>
          <Message from="jess">
            <p>
              The quote is ready. Check one thing first: the only discount in your notes was for
              Northwind, not Contoso.
            </p>
            <ShowWork
              steps={["read quote-march-v2.pdf", 'searched notes "discount"', "drafted email"]}
            />
          </Message>
        </div>
      </Part>
      <Part name="Week: Google's colors as a tint, Jess's blocks outlined; travel hatched; your windows as bands; the tack, what you moved; dashed, what may have changed; amber, at the same time">
        <div className="overflow-x-auto">
          <div className="min-w-[760px]">
            <Week {...WEEK} open={open} onOpen={setOpen} />
          </div>
        </div>
      </Part>
    </>
  );
}
