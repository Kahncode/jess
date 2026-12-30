// Jess's Markdown (components/markdown.tsx), without the elements: its inline marks, and its words alone.

/** Code, bold, italics with `*` or `_`, and a link, whose address may hold one pair of brackets: each part in its group. */
export const INLINE =
  /`([^`]+)`|\*\*(.+?)\*\*|\*([^*\s][^*]*?)\*|_([^_\s][^_]*?)_|\[([^\]]+)\]\(((?:[^()\s]|\([^()\s]*\))+)\)/g;

/** The words alone, for a line where marks don't fit: a row of a list. */
export function plainText(text: string): string {
  return text
    .replace(/^#{1,6}\s+/gm, "")
    .replace(
      INLINE,
      (_, code?: string, bold?: string, star?: string, under?: string, label?: string) =>
        plainText(code ?? bold ?? star ?? under ?? label ?? ""),
    )
    .replace(/\s+/g, " ")
    .trim();
}
