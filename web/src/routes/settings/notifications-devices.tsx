// Where notifications come (features §22, setup-notices.js): this device, which its browser must allow first, and your
// others, each with its details hidden or not. The browser is only ever asked from a tap here.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, send } from "@/api/client";
import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { allowHere, forgetHere, type Here, pushHere } from "@/lib/push-device";
import { useAssistant } from "@/lib/theme";
import { deviceName } from "@/routes/settings/device-names";
import { type Device, devicesQuery, refusalText } from "@/routes/settings/data";
import { type DevicePush, pushDevicesQuery } from "@/routes/settings/notifications-data";
import { Said, Section } from "@/routes/settings/parts";

const FAILED = "I couldn't turn them on here. Try again.";

/** What to do when this browser can't show any now. */
function Blocked({ here }: { here: Here }) {
  const { name } = useAssistant();
  if (here === "blocked")
    return (
      <p className="small" role="status">
        This browser blocks them. Open its settings for this site, from the icon beside the address
        or, for the installed app, in your device&apos;s settings. Allow notifications there, then
        come back.
      </p>
    );
  if (here === "on-home-screen")
    return (
      <div className="small grid gap-1">
        <p>On an iPhone or iPad, they come once {name} is on your home screen:</p>
        <ol className="news">
          <li>Press Share in Safari, then Add to Home Screen.</li>
          <li>Open {name} from its new icon, and sign in.</li>
          <li>Come back to this page there, and turn them on.</li>
        </ol>
      </div>
    );
  if (here === "none") return <p className="small">This browser can&apos;t show notifications.</p>;
  return null;
}

/** What the browser allows here, looked at again when you come back from changing it. */
function useHere() {
  const [here, setHere] = useState(pushHere);
  useEffect(() => {
    const look = () => {
      setHere(pushHere());
    };
    window.addEventListener("focus", look);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.removeEventListener("focus", look);
      document.removeEventListener("visibilitychange", look);
    };
  }, []);
  return [here, setHere] as const;
}

function useDeviceWrites(say: (text: string) => void) {
  const queryClient = useQueryClient();
  const done = async (work: Promise<unknown>, failed: (error: unknown) => string) => {
    say("");
    try {
      await work;
    } catch (error) {
      say(failed(error));
    }
    await queryClient.invalidateQueries({ queryKey: pushDevicesQuery.queryKey });
  };
  const plain = (error: unknown) => refusalText(error, {});
  const path = (device_id: string) => ({ params: { path: { device_id } } });
  const off = (id: string) =>
    send((init) => api.DELETE("/api/push/devices/{device_id}", { ...path(id), ...init }));
  return {
    done,
    turnOff: (device: Device) =>
      done(
        off(device.id).then(() => (device.current ? forgetHere() : undefined)),
        plain,
      ),
    hide: (device: Device, hidden: boolean) =>
      done(
        send((init) =>
          api.PUT("/api/push/devices/{device_id}/details", {
            ...path(device.id),
            body: { hidden },
            ...init,
          }),
        ),
        plain,
      ),
  };
}

type Writes = ReturnType<typeof useDeviceWrites>;

function HideLine({
  device,
  name,
  push,
  writes,
}: {
  device: Device;
  name: string;
  push: DevicePush;
  writes: Writes;
}) {
  return (
    <Line
      main={device.current ? "Hide the details here" : "Hide the details there"}
      note="Says only that something needs you"
      end={
        <Switch
          label={`Hide the details on ${name}`}
          on={push.hide_details}
          onChange={(hidden) => void writes.hide(device, hidden)}
        />
      }
    />
  );
}

/** "This phone", "This computer". */
function thisOne({ user_agent }: Device): string {
  if (/iPhone|Android.*Mobile/.test(user_agent ?? "")) return "This phone";
  return /iPad|Android/.test(user_agent ?? "") ? "This tablet" : "This computer";
}

function ThisDevice({
  device,
  push,
  writes,
}: {
  device: Device;
  push: DevicePush;
  writes: Writes;
}) {
  const [here, setHere] = useHere();
  const asking = useRef(false);
  const name = thisOne(device);
  const on = push.on && here === "allowed";
  const able = here === "ask" || here === "allowed";
  const turnOn = () => {
    if (asking.current) return;
    asking.current = true;
    void writes
      .done(allowHere().then(setHere), () => FAILED)
      .finally(() => {
        asking.current = false;
      });
  };
  return (
    <>
      <Line
        main={name}
        note="When the app isn't in front"
        end={
          able && (
            <Switch
              label={`Notifications on ${name.toLowerCase()}`}
              on={on}
              onChange={(next) => {
                if (next) turnOn();
                else void writes.turnOff(device);
              }}
            />
          )
        }
      />
      {on && <HideLine device={device} name={name.toLowerCase()} push={push} writes={writes} />}
      {!able && (
        <div className="pb-3">
          <Blocked here={here} />
        </div>
      )}
    </>
  );
}

function OtherDevice({
  device,
  push,
  writes,
}: {
  device: Device;
  push: DevicePush;
  writes: Writes;
}) {
  const name = deviceName(device, useAssistant().name);
  if (!push.on)
    return (
      <Line
        main={name}
        note="Turn them on from there, on this page"
        end={<span className="small muted">Off</span>}
      />
    );
  return (
    <>
      <Line
        main={name}
        note="Only if you aren't in the app somewhere else"
        end={
          <Switch
            label={`Notifications on ${name}`}
            on
            onChange={() => void writes.turnOff(device)}
          />
        }
      />
      <HideLine device={device} name={name} push={push} writes={writes} />
    </>
  );
}

export function Where() {
  const [said, say] = useState("");
  const writes = useDeviceWrites(say);
  const { data: devices = [] } = useQuery(devicesQuery);
  const { data: pushed } = useQuery(pushDevicesQuery);
  const ordered = [...devices].sort((a, b) => Number(b.current) - Number(a.current));
  return (
    <Section title="Where">
      <Lines>
        {pushed &&
          ordered.map((device) => {
            const push = pushed.find(({ id }) => id === device.id);
            if (!push) return null;
            const props = { device, push, writes };
            return device.current ? (
              <ThisDevice key={device.id} {...props} />
            ) : (
              <OtherDevice key={device.id} {...props} />
            );
          })}
      </Lines>
      {said && <Said text={said} />}
    </Section>
  );
}
