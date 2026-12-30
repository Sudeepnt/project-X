import {
  Calculator,
  FileArchive,
  FileText,
  Film,
  Image,
  type LucideIcon,
  NotepadText,
  QrCode,
  Table2,
  Type,
} from "lucide-react";
import { sentence } from "@/lib/format";
import type { Tool } from "./types";

export const GROUP_ICON: Record<string, LucideIcon> = {
  pdf: FileText,
  pictures: Image,
  documents: NotepadText,
  tables: Table2,
  text: Type,
  codes: QrCode,
  numbers: Calculator,
  media: Film,
  archives: FileArchive,
};

const KIND: Record<string, string> = {
  pdf: "PDF",
  png: "PNG",
  jpg: "JPG",
  webp: "WebP",
  avif: "AVIF",
  gif: "GIF",
  tiff: "TIFF",
  bmp: "BMP",
  ico: "ICO (website icon)",
  svg: "SVG",
  docx: "Word (.docx)",
  odt: "OpenDocument text (.odt)",
  rtf: "Rich text (.rtf)",
  txt: "Plain text (.txt)",
  html: "Web page (.html)",
  xlsx: "Excel (.xlsx)",
  ods: "OpenDocument sheet (.ods)",
  csv: "CSV",
  pptx: "PowerPoint (.pptx)",
  odp: "OpenDocument slides (.odp)",
  json: "JSON",
  yaml: "YAML",
  mp4: "MP4 video",
  webm: "WebM video",
  mov: "MOV video",
  mp3: "MP3 sound",
  wav: "WAV sound",
  m4a: "M4A sound",
  ogg: "OGG sound",
  a4: "A4",
  letter: "US Letter",
};

/** A choice as a person reads it: "single_pages" is "Single pages", "png" is "PNG", "X% of Y" stays as written. */
export function choiceWord(value: string): string {
  if (KIND[value]) return KIND[value];
  return /[A-Z% ]/.test(value) && !value.includes("_") ? value : sentence(value);
}

export function sizeWord(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** What the file picker lets through. The server decides in the end, from the file's bytes. */
export function accepts(tool: Tool): string | undefined {
  if (!tool.takes.length || tool.takes.includes("*")) return undefined;
  const more: Record<string, string[]> = {
    jpg: [".jpeg"],
    tiff: [".tif"],
    html: [".htm"],
    yaml: [".yml"],
    md: [".markdown"],
  };
  return tool.takes.flatMap((k) => [`.${k}`, ...(more[k] ?? [])]).join(",");
}

export function howMany(tool: Tool): string {
  const [low, high] = tool.files;
  if (high <= 1) return low ? "One file" : "A file, if you like";
  return low > 1 ? `${low} to ${high} files` : `Up to ${high} files`;
}

/** The facts a tool found, as rows to read: nested lists and records are flattened to a line each. */
export function factRows(facts: Record<string, unknown>): [string, string][] {
  const rows: [string, string][] = [];
  const say = (v: unknown): string => {
    if (v === null || v === undefined || v === "") return "—";
    if (typeof v === "boolean") return v ? "Yes" : "No";
    if (typeof v === "number") return new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 }).format(v);
    if (Array.isArray(v)) return v.length ? v.map(say).join(", ") : "None";
    if (typeof v === "object")
      return Object.entries(v as Record<string, unknown>)
        .map(([k, x]) => `${sentence(k).toLowerCase()}: ${say(x)}`)
        .join(" · ");
    return String(v);
  };
  for (const [key, value] of Object.entries(facts)) {
    if (Array.isArray(value) && value.length && typeof value[0] === "object" && value[0] !== null) {
      value.slice(0, 40).forEach((item, n) => {
        rows.push([`${sentence(key)} ${n + 1}`, say(item)]);
      });
      if (value.length > 40) rows.push(["", `and ${value.length - 40} more`]);
    } else rows.push([sentence(key), say(value)]);
  }
  return rows;
}
