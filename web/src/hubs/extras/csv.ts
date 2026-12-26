/** Reading a table a person saved from another program: which sign splits it, how its letters are written, its cells. */

/** Many programs save in the older Windows way of writing letters; reading that as the new one spoils every accent. */
export async function readText(file: File): Promise<string> {
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    const head = new Uint8Array(bytes.slice(0, 2));
    if ((head[0] === 0xff && head[1] === 0xfe) || (head[0] === 0xfe && head[1] === 0xff))
      return new TextDecoder(head[0] === 0xff ? "utf-16le" : "utf-16be").decode(bytes);
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

/** The sign that splits the first line most often, outside quotes. */
export function delimiterOf(text: string): string {
  const first =
    text
      .slice(0, 5000)
      .replace(/"[^"]*"/g, "")
      .split(/\r?\n/)
      .find((l) => l.trim()) ?? "";
  const count = (d: string) => first.split(d).length - 1;
  return [",", ";", "\t", "|"].reduce((best, d) => (count(d) > count(best) ? d : best), ",");
}

export function parse(text: string): string[][] {
  const t = text.replace(/^\ufeff/, "");
  const split = delimiterOf(t);
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let inside = false;
  for (let i = 0; i < t.length; i++) {
    const c = t[i] as string;
    if (inside) {
      if (c !== '"') cell += c;
      else if (t[i + 1] === '"') {
        cell += '"';
        i++;
      } else inside = false;
    } else if (c === '"' && !cell.trim()) {
      inside = true;
      cell = "";
    } else if (c === split) {
      row.push(cell);
      cell = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && t[i + 1] === "\n") i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (cell || row.length) rows.push([...row, cell]);
  return rows.map((r) => r.map((x) => x.trim())).filter((r) => r.some(Boolean));
}

const quote = (s: string) => (/[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
export const write = (rows: string[][]): string => `${rows.map((r) => r.map(quote).join(",")).join("\n")}\n`;
