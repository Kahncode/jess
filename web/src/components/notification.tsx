import { Logo } from "@/components/nav";

/** A notification as Jess shows it: the android, what it is about, and why now. */
export function Notification({ title, line }: { title: string; line: string }) {
  return (
    <div className="card floating notification" role="status">
      <div className="flex items-center gap-2">
        <Logo size={40} />
        <span className="min-w-0 flex-1">
          <b>{title}</b>
          <br />
          <span className="small muted">{line}</span>
        </span>
      </div>
    </div>
  );
}
