/** Plain words for what the server sends. A word nobody has listed here still reads as words. */
import { sentence } from "@/lib/format";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const word =
  (map: Record<string, Word>) =>
  (key: string): Word =>
    map[key] ?? { label: sentence(key), tone: "neutral" };
const text =
  (map: Record<string, string>) =>
  (key: string): string =>
    map[key] ?? sentence(key);

export const statusWord = word({
  on_track: { label: "On track", tone: "good" },
  needs_attention: { label: "Needs a look", tone: "warning" },
  blocked: { label: "Stuck", tone: "critical" },
});

/** How far a skill has come, all its actions together. */
export const stageWord = word({
  draft: { label: "Prepares, a person does it", tone: "neutral" },
  supervised: { label: "Asks you first", tone: "warning" },
  trusted: { label: "Works alone and tells you", tone: "good" },
});

export const levelWord = word({
  never: { label: "Never", tone: "critical" },
  draft: { label: "Drafts only", tone: "neutral" },
  ask_first: { label: "Asks first", tone: "warning" },
  run_and_tell: { label: "Does it and tells you", tone: "accent" },
  run: { label: "Does it alone", tone: "good" },
});

export const modeWord = word({
  off: { label: "Switched off", tone: "neutral" },
  shadow: { label: "On trial", tone: "accent" },
  approve: { label: "Asks you each time", tone: "warning" },
  exception: { label: "Alone within your limits", tone: "good" },
});
export const MODES: { value: string; label: string; hint: string }[] = [
  { value: "off", label: "Switched off", hint: "The AI leaves this alone. A person can still do it." },
  {
    value: "shadow",
    label: "On trial",
    hint: "The AI writes down what it would do. Nothing goes out. You say whether it was right.",
  },
  { value: "approve", label: "Asks you each time", hint: "The AI prepares it, and it goes out after a yes." },
  {
    value: "exception",
    label: "Alone within your limits",
    hint: "The AI does it and tells you, and asks about anything over your limits. This has to be earned first.",
  },
];

export const whoWord = text({
  founder: "You",
  team: "Someone on your team",
  projectx: "One of our people",
});

export const outcomeWord = word({
  executed: { label: "Done", tone: "good" },
  done: { label: "Done", tone: "good" },
  rejected: { label: "Turned down", tone: "neutral" },
  undone: { label: "Undone", tone: "warning" },
  failed: { label: "Did not work", tone: "critical" },
  pending: { label: "Waiting for your yes", tone: "warning" },
  approved: { label: "On its way", tone: "accent" },
  expired: { label: "Ran out of time", tone: "neutral" },
  cancelled: { label: "Cancelled", tone: "neutral" },
});

export const pieceWord = word({
  succeeded: { label: "Finished", tone: "good" },
  queued: { label: "Waiting to start", tone: "neutral" },
  running: { label: "In progress", tone: "accent" },
  failed: { label: "Did not work", tone: "critical" },
  dead: { label: "Did not work", tone: "critical" },
});

export const stepsBy = text({
  business: "Your own way",
  specialist: "Written by our specialist for this work",
  "built in": "The standard way",
});

export const lessonsWord = word({
  shipped: { label: "In use", tone: "good" },
  proposed: { label: "Waiting for your yes", tone: "warning" },
  rejected: { label: "Turned down", tone: "neutral" },
  reverted: { label: "Taken back", tone: "neutral" },
  superseded: { label: "Replaced", tone: "neutral" },
});

export const correctionWord = text({
  edited: "You changed it before it went out",
  rejected: "You said no",
  shadow: "It was wrong on trial",
  undone: "It was undone",
});
export const reasonWord = text({
  off_brand: "It didn't sound like you",
  wrong_facts: "The facts were wrong",
  bad_timing: "The timing was bad",
  too_salesy: "Too pushy",
  not_needed: "Not needed",
  too_expensive: "Too expensive",
  other: "Another reason",
  reversed: "It was undone afterwards",
});
export const REASONS = ["wrong_facts", "bad_timing", "not_needed", "off_brand", "too_salesy", "too_expensive", "other"];

export const checkWord = text({
  starts_by_itself: "Starts without anyone remembering",
  measured_outcome: "Ends in something that can be counted",
  in_the_record: "The result shows in your records",
  changes_next_run: "The result changes how it is done next time",
});

/** Professionals who can be called in, as the server names them. */
export const expertWord = text({
  accounting: "an accountant",
  tax: "a tax professional",
  legal: "a lawyer",
  design: "a designer",
  hr: "an HR professional",
  payroll: "a payroll specialist",
  web: "a web professional",
});

export const wayWord = text({ free: "Free", advanced: "Stronger AI", human: "A person" });
export const styleWord = text({
  save: "Free ways only",
  balanced: "Better where it clearly helps",
  best: "The best way first",
});
export const styleMeans = (s: string): string =>
  ({
    save: "Only free ways are suggested.",
    balanced: "A stronger way is suggested where it clearly beats the free one.",
    best: "The stronger way is suggested whenever there is one.",
  })[s] ?? "";

/** What a piece of work, or one step the AI took in it, was. Said as something that happened. */
const TASK: Record<string, string> = {
  "gtm.brand.draft": "Wrote a draft of your brand book",
  "gtm.content.write": "Wrote a post",
  "gtm.content.adapt": "Fitted a post to each channel",
  "gtm.content.repurpose": "Turned one piece into several",
  "gtm.inbox.triage": "Read a message and sorted it",
  "gtm.logo_advanced": "Drew a logo",
  "gtm.report.narrate": "Wrote the weekly report",
  "legal.obligations": "Read a contract for its promises and dates",
  "legal.extract_obligations": "Read a contract for its promises and dates",
  "ops.triage": "Read a customer's question and sorted it",
  "ops.triage_ticket": "Read a customer's question and sorted it",
  "ops.answer": "Drafted an answer for a customer",
  "product.match": "Matched feedback to your list of ideas and problems",
  "product.spec": "Wrote down what to build",
  "product.write_spec": "Wrote down what to build",
  "product.site_advanced": "Worked on your website",
  "spine.assistant.plan": "Worked out what you were asking for",
  "spine.context.learn": "Picked up something to remember about you or the business",
  "spine.proactive.compose": "Wrote you a short note",
  "spine.reminders.extract": "Looked for something to remind you of",
  "spine.playbooks.update": "Looked back at the week for lessons",
  "spine.bus.deliver": "Passed news between departments",
  "strategy.engine.ask": "Asked the simulation",
  "strategy.engine.explain": "Explained a simulation result",
  "strategy.simulation.ask": "Asked the simulation",
  "strategy.whatif.read": "Read your what-if question",
  "strategy.whatif.word": "Put a what-if answer into words",
  "strategy.whatif.answer": "Answered a what-if question",
};
export const taskWord = (key: string): string => TASK[key] ?? sentence(key.split(".").slice(1).join(" ") || key);
export const pieceTitle = (p: { task: string | null; work?: string[] }): string => {
  // What the AI was asked to do says more than the name of the job that asked it.
  const known = [...(p.work ?? []), p.task ?? ""].filter(Boolean);
  const best = known.find((k) => TASK[k]) ?? known[0];
  return best ? taskWord(best) : "A piece of work";
};

/** The tools a skill works with: other companies' products by their own names, ours in lower case. */
const TOOL: Record<string, string> = {
  smtp: "email",
  mcp: "connected tools",
  web: "the web",
  playwright: "a web browser",
  memory: "what it remembers",
  handshake: "links with other businesses",
  "event ingest": "what people do in your product",
  "IP register": "the list of trademarks and domains",
  x: "X",
  "1password": "1Password",
  docusign: "DocuSign",
  github: "GitHub",
  hubspot: "HubSpot",
  linkedin: "LinkedIn",
  linkedin_ads: "LinkedIn Ads",
  quickbooks: "QuickBooks",
  whatsapp: "WhatsApp",
  wordpress: "WordPress",
  youtube: "YouTube",
  zoho_crm: "Zoho CRM",
  razorpayx_payroll: "RazorpayX Payroll",
};
const BRANDS =
  /^(asana|deel|dropbox|freshdesk|google|gusto|instagram|intercom|jira|meta|netlify|notion|outlook|pipedrive|razorpay|slack|stripe|tally|trello|trustpilot|vercel|webflow|xero|zendesk|zoho)(_|$)/;
export const toolWord = (key: string): string =>
  TOOL[key] ??
  (BRANDS.test(key)
    ? key.replace(/(^|_)(\w)/g, (_, gap, c) => (gap ? " " : "") + c.toUpperCase())
    : key.replace(/_/g, " "));
