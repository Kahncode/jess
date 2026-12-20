/** How Jess knows a fact: said by you (no mark), worked out (dashed), claimed by a source (dotted). */
export type Sureness = "stated" | "inferred" | "claimed";

/** A fact, marked by how sure Jess is of it, always with the words. */
export function Fact({ text, sureness, how }: { text: string; sureness: Sureness; how: string }) {
  return (
    <p className="fact" data-sureness={sureness}>
      <span className={`sure ${sureness}`}>{text}</span>
      <br />
      <span className="small muted">{how}</span>
    </p>
  );
}
