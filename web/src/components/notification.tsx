import { Button } from "@/components/button";
import { Logo } from "@/components/nav";

export interface NotificationProps {
  title: string;
  /** Why now; when several came at once, one a line. */
  line: string;
  onOpen: () => void;
  /** Left out where it isn't offered, as on a reminder. */
  onLess?: (() => void) | undefined;
  onClose: () => void;
}

/** A notification as Jess shows it in the app: the android, what it is about, why now, and what to do with it. */
export function Notification({ title, line, onOpen, onLess, onClose }: NotificationProps) {
  return (
    <section className="card floating notification" aria-label={`Notification: ${title}`}>
      <Logo size={40} />
      <span className="told">
        <b>{title}</b>
        <br />
        <span className="small muted">{line}</span>
      </span>
      <Button action="close" small square aria-label="Close" onClick={onClose} />
      <div className="row flex flex-wrap gap-2">
        <Button action="show" small onClick={onOpen}>
          Open
        </Button>
        {onLess && (
          <Button action="less" small onClick={onLess}>
            Less of this
          </Button>
        )}
      </div>
    </section>
  );
}
