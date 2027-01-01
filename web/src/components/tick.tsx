/** "Don't ask again", unticked on every new card: on an approval, and on an offer. No key sets it: only a press, or the space bar on it. */
export function Tick({
  text,
  ticked,
  onTick,
}: {
  text: string;
  ticked: boolean;
  onTick: (ticked: boolean) => void;
}) {
  return (
    <label className="allow">
      <input
        type="checkbox"
        checked={ticked}
        onChange={(event) => {
          onTick(event.target.checked);
        }}
      />
      {text}
    </label>
  );
}
