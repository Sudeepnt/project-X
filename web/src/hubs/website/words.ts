/** Plain words for what the server sends. Anything new the server starts sending still reads as words. */
import { sentence } from "@/lib/format";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const word = (map: Record<string, Word>, key: string | null | undefined): Word =>
  (key ? map[key] : undefined) ?? { label: key ? sentence(key) : "Unknown", tone: "neutral" };
const plain = (map: Record<string, string>, key: string | null | undefined): string =>
  (key ? map[key] : undefined) ?? (key ? sentence(key) : "");

export const WAITING: Word = { label: "Waiting for your yes", tone: "warning" };

const SITE: Record<string, Word> = {
  draft: { label: "Draft", tone: "neutral" },
  published: { label: "Live", tone: "good" },
  publishing: { label: "Going live", tone: "accent" },
};
export const siteWord = (status: string): Word => word(SITE, status);

const WAY: Record<string, string> = { free: "From a theme", advanced: "Written by AI", human: "Agency asked" };
export const wayWord = (way: string): string => plain(WAY, way);

const SECTION: Record<string, { name: string; hint: string }> = {
  hero: { name: "Big headline", hint: "The first thing people read, with one button that leads to your contact page." },
  features: { name: "Reasons to choose you", hint: "A few short cards, each with a title and a line." },
  services: {
    name: "What you offer, with prices",
    hint: "A card for each thing you sell: name, a line, and the price.",
  },
  text: { name: "Plain text", hint: "A heading and a few paragraphs. Leave an empty line to start a new paragraph." },
  proof: { name: "What customers say", hint: "Real words from real customers, and who said them." },
  faq: { name: "Questions and answers", hint: "The questions people ask before they buy, with your answers." },
  contact: { name: "Contact form", hint: "Name, email and message. What people send shows up under Messages." },
};
export const SECTION_TYPES = Object.keys(SECTION);
export const sectionName = (type: string): string => SECTION[type]?.name ?? sentence(type);
export const sectionHint = (type: string): string => SECTION[type]?.hint ?? "";
/** Which section kinds hold a list of cards, and what each card's boxes are called. */
const ITEM_LABELS: Record<string, { title: string; text: string; price?: string; add: string }> = {
  features: { title: "Reason", text: "A line about it", add: "Add a reason" },
  services: {
    title: "Name",
    text: "A line about it",
    price: "Price, as you want it shown",
    add: "Add something you offer",
  },
  proof: { title: "What they said", text: "Who said it", add: "Add a quote" },
  faq: { title: "Question", text: "Answer", add: "Add a question" },
};
export const itemLabels = (type: string) => ITEM_LABELS[type] ?? null;

const DOMAIN: Record<string, Word> = {
  verified: { label: "Connected", tone: "good" },
  pending: { label: "Waiting for your records", tone: "warning" },
  failed: { label: "Could not connect", tone: "critical" },
};
export const domainWord = (status: string): Word => word(DOMAIN, status);

/* ------------------------------------------------------------------ the living site */

const WHERE: Record<string, string> = {
  strip: "A line under the menu",
  bar: "A line at the foot of the screen",
  hero_button: "The main button",
  contact: "Next to the contact form",
  order: "The order of the page",
};
export const whereWord = (where: string): string => plain(WHERE, where);

const NUDGE: Record<string, Word> = {
  approved: { label: "Live", tone: "good" },
  needs_your_yes: WAITING,
  changed_needs_your_yes: { label: "Changed, waiting for your yes", tone: "warning" },
  off: { label: "Off", tone: "neutral" },
  on: { label: "On", tone: "good" },
};
const NUDGE_NOT_SENT: Record<string, Word> = {
  needs_your_yes: { label: "Needs your yes", tone: "warning" },
  changed_needs_your_yes: { label: "Changed, needs your yes", tone: "warning" },
};
/** "Waiting" only once a request has really been sent; before that the words still need sending. */
export const nudgeWord = (status: string, sent: boolean): Word =>
  (sent ? undefined : NUDGE_NOT_SENT[status]) ?? word(NUDGE, status);

const LIVE_STATE: Record<string, Word> = {
  on: { label: "On", tone: "good" },
  off: { label: "Off", tone: "neutral" },
  waiting_for_words: WAITING,
  not_published: { label: "Needs a live website", tone: "neutral" },
};
export const liveWord = (state: string): Word => word(LIVE_STATE, state);

const PLACEHOLDER: Record<string, { label: string; example: string }> = {
  offer: { label: "The service they looked at", example: "your service" },
  business: { label: "Your business name", example: "your business" },
  reply_time: { label: "Your measured reply time", example: "the measured time" },
};
export const placeholderLabel = (name: string): string => PLACEHOLDER[name]?.label ?? sentence(name);

const WHO: Record<string, string> = {
  everyone: "Everyone",
  interested: "Someone who read about a service",
  returning: "Someone who came back",
  returning_interested: "Someone who came back after reading about a service",
  enquired: "Someone who already wrote to you",
};
export const whoWord = (who: string): string => plain(WHO, who);

/* ------------------------------------------------------------------ what the business sells */

const KIND: Record<string, string> = { service: "Service", product: "Product", plan: "Plan", other: "Other" };
export const kindWord = (kind: string): string => plain(KIND, kind);
const SOURCE: Record<string, string> = {
  site: "From your website",
  brand: "From your brand book",
  person: "Changed by hand",
};
export const sourceWord = (source: string): string => plain(SOURCE, source);

/* ------------------------------------------------------------------ campaign pages */

const CAMPAIGN_KIND: Record<string, { name: string; hint: string }> = {
  newsletter: { name: "Sign up for news", hint: "People leave their email to hear from you." },
  lead_magnet: { name: "Get a free guide", hint: "People leave their email and get something useful." },
  consult: { name: "Book a call", hint: "People ask you to call them back." },
  waitlist: { name: "Join a waiting list", hint: "For something that is not ready yet." },
  webinar: { name: "Save a seat", hint: "For a talk or an event with a date." },
  media_kit: { name: "Get advertising rates", hint: "For businesses that want to advertise with you." },
  generic: { name: "A simple contact form", hint: "A headline and a form, nothing else." },
};
export const campaignKind = (kind: string): string => CAMPAIGN_KIND[kind]?.name ?? sentence(kind);
export const campaignHint = (kind: string): string => CAMPAIGN_KIND[kind]?.hint ?? "";

const CAMPAIGN: Record<string, Word> = {
  draft: { label: "Draft", tone: "neutral" },
  published: { label: "Live", tone: "good" },
};
export const campaignWord = (status: string): Word => word(CAMPAIGN, status);

const FIELD: Record<string, string> = {
  email: "Email",
  name: "Name",
  company: "Company",
  phone: "Phone",
  message: "Message",
};
export const fieldWord = (field: string): string => plain(FIELD, field);

const CHECK: Record<string, string> = {
  published_site: "Your website is live",
  page_titles: "Every page has a title",
  unique_titles: "No two pages share a title",
  descriptions: "Every page has a short description",
  one_main_heading: "Every page has one main heading",
  enough_words: "There is enough to read",
  name_on_site: "Your business name is on the site",
  alt_text: "Pictures are described in words",
  contact_details: "An email or phone number is shown",
  description_set: "Your business is described",
};
export const checkWord = (check: string): string => plain(CHECK, check);

const DESK: Record<string, Word> = {
  open: { label: "Waiting for a quote", tone: "warning" },
  quoted: { label: "Quote ready", tone: "accent" },
  accepted: { label: "Being built", tone: "accent" },
  signed_off: { label: "Finished", tone: "good" },
  filed: { label: "Finished", tone: "good" },
  returned: { label: "Sent back", tone: "neutral" },
  ended: { label: "Ended", tone: "neutral" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};
export const deskWord = (status: string): Word => word(DESK, status);

/** "Our prices" becomes "our-prices": the last part of a page's address. */
export const toSlug = (title: string): string =>
  title
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 41);
export const SLUG_OK = /^[a-z0-9][a-z0-9-]{0,40}$/;
