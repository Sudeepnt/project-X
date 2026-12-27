/** The style guide's simple marks (#, -, >) turned into headings and lists: to read, to copy and to print. */
import type { ReactNode } from "react";

type Block = { kind: "title" | "head" | "line" | "quote"; text: string } | { kind: "list"; items: string[] };

export function blocksOf(text: string): Block[] {
  const out: Block[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const last = out[out.length - 1];
    if (line.startsWith("## ")) out.push({ kind: "head", text: line.slice(3) });
    else if (line.startsWith("# ")) out.push({ kind: "title", text: line.slice(2) });
    else if (line.startsWith("> ")) out.push({ kind: "quote", text: line.slice(2) });
    else if (line.startsWith("- ")) {
      if (last?.kind === "list") last.items.push(line.slice(2));
      else out.push({ kind: "list", items: [line.slice(2)] });
    } else out.push({ kind: "line", text: line });
  }
  return out;
}

const HEX = /#[0-9a-f]{6}\b/i;
/** A colour's line gets a small sample of the colour itself. */
function withColour(text: string): ReactNode {
  const hex = text.match(HEX)?.[0];
  if (!hex) return text;
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="size-4 shrink-0 rounded-full ring-1 ring-hairline" style={{ background: hex }} />
      {text}
    </span>
  );
}

export function GuideText({ text }: { text: string }) {
  return (
    <div className="space-y-3 text-[15px] leading-relaxed break-words">
      {blocksOf(text).map((b, i) => {
        const key = `${b.kind}-${i}`;
        if (b.kind === "title")
          return (
            <h3 key={key} className="text-[20px] font-semibold tracking-[-0.02em]">
              {b.text}
            </h3>
          );
        if (b.kind === "head")
          return (
            <h4 key={key} className="pt-3 text-[16px] font-semibold">
              {b.text}
            </h4>
          );
        if (b.kind === "quote")
          return (
            <p key={key} className="border-s-2 border-hairline ps-3 text-text-2 italic">
              {b.text}
            </p>
          );
        if (b.kind === "list")
          return (
            <ul key={key} className="space-y-1">
              {b.items.map((x) => (
                <li key={x}>{withColour(x)}</li>
              ))}
            </ul>
          );
        return <p key={key}>{b.text}</p>;
      })}
    </div>
  );
}

/** Without the marks, for pasting into an email. */
export const plainGuide = (text: string): string =>
  text
    .split("\n")
    .map((l) => l.replace(/^#+ /, "").replace(/^> (.*)$/, "“$1”"))
    .join("\n");

/** Print only the guide, not the whole screen: a page of its own, made here and thrown away after. */
export function printGuide(text: string) {
  const frame = document.createElement("iframe");
  frame.title = "Style guide to print";
  frame.style.cssText = "position:fixed;inset-inline-end:0;bottom:0;width:0;height:0;border:0";
  document.body.append(frame);
  const doc = frame.contentDocument;
  const win = frame.contentWindow;
  if (!doc || !win) return frame.remove();
  doc.title = "Style guide";
  doc.body.style.cssText = "font:12pt/1.5 system-ui,sans-serif;margin:2cm";
  const put = (tag: string, words: string, into: HTMLElement = doc.body) => {
    const el = doc.createElement(tag);
    el.textContent = words;
    into.append(el);
    return el;
  };
  for (const b of blocksOf(text)) {
    if (b.kind === "list") {
      const ul = put("ul", "");
      for (const x of b.items) put("li", x, ul);
    } else put({ title: "h1", head: "h2", quote: "blockquote", line: "p" }[b.kind], b.text);
  }
  win.addEventListener("afterprint", () => setTimeout(() => frame.remove(), 0));
  win.focus();
  win.print();
}
