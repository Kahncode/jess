// Settings, Devices (setup-devices.js): where you are signed in, each with Sign out, and the passkeys that sign in, each
// with Remove but the last. Neither can be undone: signing out ends the session at once, and removing a passkey says
// first which devices it signs out.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send } from "@/api/client";
import { Command } from "@/components/command";
import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { Line, Lines } from "@/components/surfaces";
import { addPasskey, type AddResult, type Ceremony, confirmAdding } from "@/lib/passkeys";
import { deviceName, inSentence, passkeyName } from "@/routes/settings/device-names";
import {
  type Device,
  devicesQuery,
  type Passkey,
  passkeysQuery,
  refusalText,
} from "@/routes/settings/data";
import { Said, Section } from "@/routes/settings/parts";
import { useFormat } from "@/shell/format";
import { useSignedOut } from "@/shell/signed-out";
import { useAssistant } from "@/lib/theme";

const ADDED: Record<AddResult, string> = {
  added: "Added a passkey.",
  "no-passkey": "No passkey was added.",
  refused: "That passkey was refused. Try again.",
  unreachable: "I can't be reached right now. Try again.",
};

const NOT_CONFIRMED: Record<Exclude<AddResult, "added">, string> = {
  "no-passkey": "No passkey answered, so none was added.",
  refused: "That passkey was refused, so none was added. Try again.",
  unreachable: ADDED.unreachable,
};

/** After a change here: the lists again, or sign in when this device was signed out. */
function useAfter() {
  const queryClient = useQueryClient();
  const signedOut = useSignedOut();
  return (thisDevice: boolean) => {
    if (thisDevice) signedOut();
    else {
      void queryClient.invalidateQueries({ queryKey: devicesQuery.queryKey });
      void queryClient.invalidateQueries({ queryKey: passkeysQuery.queryKey });
    }
  };
}

function DeviceLine({ device, onSignOut }: { device: Device; onSignOut: () => void }) {
  const format = useFormat();
  const name = deviceName(device, useAssistant().name);
  return (
    <Line
      main={name}
      note={device.current ? "This device, now" : format.ago(device.last_used_at)}
      end={
        <Button action="sign-out" small aria-label={`Sign out ${name}`} onClick={onSignOut}>
          Sign out
        </Button>
      }
    />
  );
}

function SignedIn({ devices, say }: { devices: Device[]; say: (text: string) => void }) {
  const after = useAfter();
  const signOut = (device: Device) => {
    send((init) =>
      api.DELETE("/api/devices/{device_id}", {
        params: { path: { device_id: device.id } },
        ...init,
      }),
    ).then(
      () => {
        after(device.current);
      },
      (error: unknown) => {
        say(refusalText(error, { device_not_found: "That device was signed out already." }));
        after(false);
      },
    );
  };
  return (
    <Section
      title="Where you are signed in"
      sub="A device is signed out by itself after 90 days without use."
    >
      <Lines>
        {devices.map((device) => (
          <DeviceLine
            key={device.id}
            device={device}
            onSignOut={() => {
              signOut(device);
            }}
          />
        ))}
      </Lines>
    </Section>
  );
}

/** What removing a passkey signs out: "the 2 devices that used it, this one included". */
function signsOut(passkey: Passkey, devices: Device[]): string {
  const using = devices.filter((device) => device.passkey_id === passkey.id);
  if (!using.length) return "No device is signed in with it now.";
  const here = using.some((device) => device.current);
  if (using.length === 1)
    return here ? "It also signs out this device." : "It also signs out a device that used it.";
  const these = `It also signs out the ${String(using.length)} devices that used it`;
  return here ? `${these}, this one included.` : `${these}.`;
}

function PasskeyLine({
  passkey,
  last,
  onRemove,
}: {
  passkey: Passkey;
  last: boolean;
  onRemove: () => void;
}) {
  const format = useFormat();
  const used = passkey.last_used_at
    ? `used ${inSentence(format.when(passkey.last_used_at))}`
    : "never used";
  const name = passkeyName(passkey.multi_device);
  return (
    <Line
      main={name}
      note={`Added ${format.date(passkey.created_at)}, ${used}`}
      end={
        last ? (
          <span className="small muted">Your only one, so it stays</span>
        ) : (
          <Button action="delete" small aria-label={`Remove ${name}`} onClick={onRemove}>
            Remove
          </Button>
        )
      }
    />
  );
}

function usePasskeyWrites(devices: Device[], say: (text: string) => void) {
  const after = useAfter();
  const remove = (passkey: Passkey) => {
    const here = devices.some((d) => d.current && d.passkey_id === passkey.id);
    send((init) =>
      api.DELETE("/api/passkeys/{passkey_id}", {
        params: { path: { passkey_id: passkey.id } },
        ...init,
      }),
    ).then(
      () => {
        after(here);
      },
      (error: unknown) => {
        say(refusalText(error, { last_passkey: "This is your only passkey, so it stays." }));
        after(false);
      },
    );
  };
  return { remove };
}

/**
 * Add a passkey, in two presses: one you have answers, then the new one is created. Each has its own press because
 * Safari asks for a passkey only from one.
 */
function AddPasskey({ say }: { say: (text: string) => void }) {
  const after = useAfter();
  const [allowed, setAllowed] = useState<Ceremony | null>(null);
  const confirm = async () => {
    say("");
    const confirmed = await confirmAdding();
    if (typeof confirmed === "string") say(NOT_CONFIRMED[confirmed]);
    else setAllowed(confirmed);
  };
  const create = async (ceremony: Ceremony) => {
    setAllowed(null);
    say(ADDED[await addPasskey(ceremony)]);
    after(false);
  };
  if (!allowed)
    return (
      <div className="grid gap-2">
        <div>
          <Button action="passkey" onClick={() => void confirm()}>
            Add a passkey
          </Button>
        </div>
        <p className="small muted">I ask for one you have first.</p>
      </div>
    );
  return (
    <div className="grid gap-2">
      <p role="status">Confirmed. Now create the new one, on this device or another.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" action="passkey" autoFocus onClick={() => void create(allowed)}>
          Create a passkey
        </Button>
        <Button
          action="close"
          onClick={() => {
            setAllowed(null);
          }}
        >
          Don't add one
        </Button>
      </div>
    </div>
  );
}

function Passkeys({ devices, say }: { devices: Device[]; say: (text: string) => void }) {
  const { data: passkeys = [] } = useQuery(passkeysQuery);
  const [removing, setRemoving] = useState<Passkey | null>(null);
  const writes = usePasskeyWrites(devices, say);
  const { name } = useAssistant();
  return (
    <Section
      title="Passkeys"
      sub={`What opens ${name}. Removing one also signs out the devices that used it.`}
    >
      <Lines>
        {passkeys.map((passkey) => (
          <PasskeyLine
            key={passkey.id}
            passkey={passkey}
            last={passkeys.length === 1}
            onRemove={() => {
              setRemoving(passkey);
            }}
          />
        ))}
      </Lines>
      <AddPasskey say={say} />
      <ConfirmDialog
        open={removing !== null}
        title="Remove this passkey?"
        text={removing ? signsOut(removing, devices) : ""}
        confirm="Remove"
        keep="Keep it"
        onConfirm={() => {
          setRemoving(null);
          if (removing) writes.remove(removing);
        }}
        onClose={() => {
          setRemoving(null);
        }}
      />
    </Section>
  );
}

export function DevicesPage() {
  const { data: devices = [] } = useQuery(devicesQuery);
  const [said, say] = useState("");
  return (
    <div className="two">
      <div className="page">
        <SignedIn devices={devices} say={say} />
      </div>
      <div className="page">
        <Passkeys devices={devices} say={say} />
        <Section title="If you lose them all">
          <Command>jess setup-code</Command>
          <p className="muted">
            Run this on your server. It prints a code that creates a new passkey.
          </p>
        </Section>
        {said && <Said text={said} />}
      </div>
    </div>
  );
}
