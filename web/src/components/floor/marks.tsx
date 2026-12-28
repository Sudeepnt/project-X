/**
 * The signs of the live view: a small tile for each agent and department, the dot that says what it is doing, and the
 * dot beside a person who is at their desk. Colour never says anything alone: a word is always next to it.
 */
import {
  AlarmClock,
  AppWindow,
  Archive,
  BadgeDollarSign,
  BellRing,
  Blocks,
  BookOpen,
  BookText,
  Bot,
  Brush,
  Bug,
  Calculator,
  CalendarCheck,
  CalendarDays,
  ChartColumn,
  ClipboardCheck,
  ClipboardList,
  Compass,
  Contact,
  FileCheck,
  FileMinus,
  FilePen,
  FileSearch,
  FileSignature,
  FileText,
  Flag,
  FlaskConical,
  FolderKanban,
  Gauge,
  Gavel,
  Globe,
  GraduationCap,
  HandCoins,
  Handshake,
  Headset,
  HeartPulse,
  Hourglass,
  IdCard,
  Inbox,
  KeyRound,
  Landmark,
  LayoutTemplate,
  LifeBuoy,
  Lightbulb,
  LineChart,
  ListChecks,
  LogOut,
  type LucideIcon,
  Mail,
  Megaphone,
  Mic,
  Newspaper,
  NotebookPen,
  PenLine,
  Plane,
  Podcast,
  Presentation,
  ReceiptText,
  RefreshCw,
  Scale,
  ScanSearch,
  ScrollText,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Star,
  Store,
  Tag,
  Target,
  Telescope,
  Ticket,
  TreePalm,
  Truck,
  UserPlus,
  UserSearch,
  UsersRound,
  Wallet,
  Waypoints,
} from "lucide-react";
import { Avatar } from "@/components/ui/marks";
import { cn } from "@/lib/cn";
import type { AgentState } from "./data";

type Tone = "violet" | "green" | "blue" | "orange" | "cyan" | "yellow" | "ink";

const DEPARTMENT: Record<string, { icon: LucideIcon; tone: Tone }> = {
  spine: { icon: Sparkles, tone: "ink" },
  gtm: { icon: Megaphone, tone: "violet" },
  finance: { icon: HandCoins, tone: "green" },
  ops: { icon: LifeBuoy, tone: "blue" },
  people: { icon: UsersRound, tone: "orange" },
  legal: { icon: Scale, tone: "cyan" },
  product: { icon: Globe, tone: "blue" },
  strategy: { icon: Compass, tone: "violet" },
  network: { icon: Store, tone: "green" },
  compliance: { icon: CalendarCheck, tone: "cyan" },
  projectx: { icon: Headset, tone: "ink" },
};
/** The start of an agent's key names its department, but for these few that sit in another one. */
const SITS_IN: Record<string, string> = { success: "ops", admin: "legal", assistant: "spine" };

const AGENT: Record<string, LucideIcon> = {
  assistant: Sparkles,
  "spine.browser": AppWindow,
  "spine.calendar": CalendarDays,
  "spine.apps": Blocks,
  "gtm.publisher": PenLine,
  "gtm.nurture": Mail,
  "gtm.ads": BadgeDollarSign,
  "gtm.brand": BookOpen,
  "gtm.campaigns": Megaphone,
  "gtm.inbox": Inbox,
  "gtm.landing": LayoutTemplate,
  "gtm.newsletter": Newspaper,
  "gtm.pr": Contact,
  "gtm.reviews": Star,
  "gtm.safety": ShieldAlert,
  "gtm.speaking": Mic,
  "gtm.podcast": Podcast,
  "gtm.events": Ticket,
  "gtm.visibility": ScanSearch,
  "gtm.style_guide": Brush,
  "gtm.lead_research": UserSearch,
  "gtm.outreach": Send,
  "gtm.meetings": NotebookPen,
  "gtm.pipeline": Waypoints,
  "gtm.proposals": FilePen,
  "gtm.partners": Handshake,
  "gtm.learning": RefreshCw,
  "gtm.experiments": FlaskConical,
  "gtm.goals": Target,
  "finance.billing": ReceiptText,
  "finance.collections": BellRing,
  "finance.payables": Wallet,
  "finance.books": BookText,
  "finance.tax": Landmark,
  "finance.quotes": FileText,
  "finance.credits": FileMinus,
  "finance.usage": Gauge,
  "finance.forecast": LineChart,
  "finance.reports": ChartColumn,
  "finance.investors": Presentation,
  "ops.delivery": FolderKanban,
  "ops.support": LifeBuoy,
  "ops.quality": ClipboardCheck,
  "ops.capacity": Hourglass,
  "ops.vendors": Truck,
  "success.health": HeartPulse,
  "success.renewals": RefreshCw,
  "success.onboarding": UserPlus,
  "success.knowledge": Lightbulb,
  "people.payroll": Calculator,
  "people.onboarding": UserPlus,
  "people.offboarding": LogOut,
  "people.reviews": Star,
  "people.learning": GraduationCap,
  "people.claims": ReceiptText,
  "people.contractors": IdCard,
  "people.leave": TreePalm,
  "people.hiring": UserSearch,
  "legal.contracts": ScrollText,
  "legal.esign": FileSignature,
  "legal.ip": ShieldCheck,
  "legal.privacy": KeyRound,
  "legal.tasks": FileCheck,
  "legal.collections": Gavel,
  "admin.subscriptions": AppWindow,
  "admin.procurement": ShoppingCart,
  "admin.travel": Plane,
  "admin.records": Archive,
  "admin.tasks": KeyRound,
  "product.monitoring": HeartPulse,
  "product.bugs": Bug,
  "product.analytics": ChartColumn,
  "product.website": Globe,
  "strategy.review": ListChecks,
  "strategy.pricing": Tag,
  "strategy.board": Presentation,
  "strategy.risks": Flag,
  "strategy.demand": Search,
  "strategy.scenarios": Telescope,
  "network.handshake": CalendarDays,
  "network.referrals": Handshake,
  "network.village": Store,
  "compliance.calendar": AlarmClock,
  "compliance.audit": FileSearch,
  "compliance.filing": ClipboardList,
};

export const departmentOf = (agent: string): string => {
  const first = agent.split(".")[0] ?? agent;
  return SITS_IN[first] ?? first;
};
const toneOf = (agent: string): Tone => DEPARTMENT[departmentOf(agent)]?.tone ?? "blue";

const TILE: Record<Tone, string> = {
  violet: "bg-tone-violet-bg text-tone-violet-fg",
  green: "bg-tone-green-bg text-tone-green-fg",
  blue: "bg-tone-blue-bg text-tone-blue-fg",
  orange: "bg-tone-orange-bg text-tone-orange-fg",
  cyan: "bg-tone-cyan-bg text-tone-cyan-fg",
  yellow: "bg-tone-yellow-bg text-tone-yellow-fg",
  ink: "bg-primary text-primary-foreground",
};
/** The colours of a block that stands for an agent's work on a line of the day. */
export const tileOf = (agent: string) => {
  const tone = toneOf(agent);
  return tone === "ink" ? "bg-muted ring-1 ring-border" : TILE[tone];
};
/** The colour of a thin bar or a cursor that belongs to an agent. */
export const barColor = (agent: string) => {
  const tone = toneOf(agent);
  return tone === "ink" ? "var(--foreground)" : `var(--tone-${tone}-solid)`;
};
/** A soft ground behind an agent's little screen. */
export const groundOf = (agent: string) => {
  const tone = toneOf(agent);
  const c = tone === "ink" ? "var(--foreground)" : `var(--tone-${tone}-solid)`;
  return `radial-gradient(120% 90% at 12% 0%, color-mix(in oklab, ${c} 26%, transparent), transparent 62%), radial-gradient(110% 100% at 100% 100%, color-mix(in oklab, ${c} 20%, transparent), transparent 60%), var(--muted)`;
};

/** An agent: its own small sign in its department's colour. Grey while it has nothing on, amber while it needs a yes. */
export function AgentMark({ agent, state, size = 28 }: { agent: string; state?: AgentState; size?: number }) {
  // A department's own key stands for its head.
  const Icon = AGENT[agent] ?? DEPARTMENT[agent]?.icon ?? Bot;
  const quiet = state === "quiet" || state === "waiting";
  return (
    <span
      aria-hidden
      className={cn(
        "relative flex shrink-0 items-center justify-center rounded-lg transition-colors duration-500",
        state === "needs_you"
          ? "bg-tone-yellow-bg text-tone-yellow-fg ring-1 ring-tone-yellow-border"
          : quiet
            ? "bg-muted text-muted-foreground"
            : TILE[toneOf(agent)],
      )}
      style={{ width: size, height: size }}
    >
      <Icon style={{ width: size * 0.52, height: size * 0.52 }} strokeWidth={1.9} />
    </span>
  );
}

export function DepartmentMark({ department, size = 36 }: { department: string; size?: number }) {
  const d = DEPARTMENT[department] ?? { icon: Bot, tone: "blue" as Tone };
  const Icon = d.icon;
  return (
    <span
      aria-hidden
      className={cn("flex shrink-0 items-center justify-center rounded-[10px]", TILE[d.tone])}
      style={{ width: size, height: size }}
    >
      <Icon style={{ width: size * 0.5, height: size * 0.5 }} strokeWidth={1.8} />
    </span>
  );
}

const DOT: Record<AgentState, string> = {
  working: "bg-success-solid",
  needs_you: "bg-warning-solid",
  with_us: "bg-info-solid",
  waiting: "bg-muted-foreground/50",
  quiet: "bg-muted-foreground/35",
};

/** The dot before a word about state. It beats only while something runs this very moment. */
export function StateDot({ state, beat, className }: { state: AgentState; beat?: boolean; className?: string }) {
  return (
    <span aria-hidden className={cn("relative flex size-2 shrink-0", className)}>
      {beat ? (
        <span className={cn("absolute inset-0 rounded-full opacity-60 motion-safe:animate-ping", DOT[state])} />
      ) : null}
      <span className={cn("relative size-2 rounded-full", DOT[state])} />
    </span>
  );
}

/** A person with the sign of being at their desk. The word for it stands beside them. */
export function PersonMark({ name, here, size = 32 }: { name: string; here?: boolean; size?: number }) {
  return (
    <span aria-hidden className="relative shrink-0">
      <Avatar name={name} size={size} />
      {here === undefined ? null : (
        <span
          className={cn(
            "absolute -end-0.5 -bottom-0.5 size-2.5 rounded-full ring-2 ring-card",
            here ? "bg-success-solid" : "bg-muted-foreground/40",
          )}
        />
      )}
    </span>
  );
}
