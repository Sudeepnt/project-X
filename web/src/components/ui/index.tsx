/**
 * What every page is built from. The looks and the behaviour are Panelo's (components/panelo); this file says which of
 * them we use, under the names our pages know. docs/DESIGN.md has the rules.
 */
import { ArrowDownRight, ArrowUpRight, Loader2, X } from "lucide-react";
import {
  type ButtonHTMLAttributes,
  type ComponentProps,
  forwardRef,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type ReactElement,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
  useId,
} from "react";
import { Switch as SwitchBase, SwitchThumb } from "@/components/panelo/base/switch";
import { Tabs as TabsBase, TabsList as TabsListBase, TabsPanel, TabsTab } from "@/components/panelo/base/tabs";
import { buttonVariants } from "@/components/panelo/ui/button";
import {
  DialogDescription,
  DialogTitle,
  Dialog as PanelDialog,
  DialogClose as PanelDialogClose,
  DialogContent as PanelDialogContent,
  DialogTrigger as PanelDialogTrigger,
} from "@/components/panelo/ui/dialog";
import {
  Sheet as PanelSheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/panelo/ui/sheet";
import {
  TooltipProvider as PanelTooltipProvider,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/panelo/ui/tooltip";
import { cn } from "@/lib/cn";

/* ------------------------------------------------------------------ Button */

type Variant = "primary" | "secondary" | "ghost" | "danger" | "plain";
type Size = "sm" | "md" | "lg" | "icon";

const variants: Record<Variant, string> = {
  primary: buttonVariants({ variant: "default", size: null }),
  secondary: cn(
    buttonVariants({ variant: "outline", size: null }),
    "border-input bg-card shadow-xs hover:bg-[color-mix(in_oklab,var(--card),var(--foreground)_4%)] dark:bg-muted dark:hover:bg-accent",
  ),
  ghost: cn(buttonVariants({ variant: "ghost", size: null }), "text-foreground/80"),
  danger: cn(
    buttonVariants({ variant: "default", size: null }),
    "bg-destructive-solid text-white hover:bg-destructive-solid/85",
  ),
  plain: cn(buttonVariants({ variant: "link", size: null }), "h-auto px-0 text-link"),
};
const sizes: Record<Size, string> = {
  // A finger needs more room than a mouse, so every size grows on a touch screen.
  sm: "h-8 gap-1.5 px-2.5 text-[13px] pointer-coarse:h-10",
  md: "h-9 gap-2 px-3.5 pointer-coarse:h-11",
  lg: "h-11 gap-2 px-5 text-[15px]",
  icon: "size-9 pointer-coarse:size-11",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", loading, icon, className, children, disabled, ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      type={props.type ?? "button"}
      disabled={disabled || loading}
      className={cn("select-none", variants[variant], variant === "plain" ? "gap-1.5" : sizes[size], className)}
      {...props}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

/* ------------------------------------------------------------------ Form fields */

const fieldBase =
  "w-full min-w-0 rounded-lg border border-input bg-card px-3 text-base text-foreground shadow-xs outline-none transition-[border-color,box-shadow] duration-150 placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-60 aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20 md:text-sm dark:bg-muted";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className, ...props },
  ref,
) {
  return <input ref={ref} className={cn(fieldBase, "h-9 pointer-coarse:h-11", className)} {...props} />;
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea(
  { className, ...props },
  ref,
) {
  return <textarea ref={ref} className={cn(fieldBase, "min-h-24 py-2 leading-relaxed", className)} {...props} />;
});

/** The device's own list opens (best on a phone and for a screen reader); closed, it looks like Panelo's. */
export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function Select(
  { className, children, ...props },
  ref,
) {
  return (
    <select
      ref={ref}
      className={cn(fieldBase, "h-9 appearance-none bg-no-repeat pe-8 pointer-coarse:h-11", className)}
      {...props}
      style={{
        backgroundImage:
          "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='%23808080' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m7 15 5 5 5-5M7 9l5-5 5 5'/%3E%3C/svg%3E\")",
        backgroundPosition: "right 10px center",
      }}
    >
      {children}
    </select>
  );
});

export function Field({
  label,
  hint,
  error,
  children,
  className,
}: {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  children: (id: string) => ReactNode;
  className?: string;
}) {
  const id = useId();
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={id} className="block text-[13px] font-medium text-foreground/80">
        {label}
      </label>
      {children(id)}
      {error ? (
        <p className="text-[13px] text-destructive" role="alert">
          {error}
        </p>
      ) : hint ? (
        <p className="text-[13px] text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ Surfaces */

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-xl bg-card ring-1 ring-border", className)} {...props} />;
}

export function CardHeader({
  title,
  subtitle,
  action,
  icon,
  className,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  /** A small sign before the title, for a card on a dashboard. */
  icon?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex items-start justify-between gap-4 px-4 pt-4 pb-3 sm:px-5", className)}>
      <div className="min-w-0">
        <h2 className="flex items-center gap-2 text-[15px] leading-6 font-semibold tracking-[-0.01em]">
          {icon ? <span className="text-muted-foreground [&_svg]:size-4">{icon}</span> : null}
          <span className="min-w-0">{title}</span>
        </h2>
        {subtitle ? <p className="mt-0.5 text-[13px] text-muted-foreground">{subtitle}</p> : null}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
      <div className="min-w-0">
        <h1 className="text-2xl leading-8 font-semibold tracking-[-0.02em]">{title}</h1>
        {subtitle ? <p className="mt-1 max-w-[72ch] text-sm text-pretty text-muted-foreground">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

/** Something wider than the screen: it scrolls inside its own box, by touch, wheel or the arrow keys. */
export function ScrollX({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: without it nobody can scroll here with a keyboard
    <section aria-label={label} tabIndex={0} className={cn("overflow-x-auto rounded-md", className)}>
      {children}
    </section>
  );
}

/* ------------------------------------------------------------------ Badges & status */

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
const tones: Record<Tone, string> = {
  neutral: "bg-muted text-foreground/80",
  accent: "bg-info/10 text-info",
  good: "bg-success/10 text-success",
  warning: "bg-warning-solid/20 text-warning",
  critical: "bg-destructive/10 text-destructive",
};

/**
 * A word about a thing, in a small pill. How it is doing (good, a warning, a problem) also gets a dot. The word
 * always says it: the colour never stands alone.
 */
export function Badge({
  tone = "neutral",
  className,
  children,
}: {
  tone?: Tone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex h-[22px] w-fit shrink-0 items-center gap-1.5 rounded-full px-2 text-xs font-medium whitespace-nowrap",
        tones[tone],
        className,
      )}
    >
      {tone === "neutral" || tone === "accent" ? null : (
        <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-current" />
      )}
      {children}
    </span>
  );
}

/** Up or down against the time before, with the arrow that says it without the colour. */
export function Delta({
  up,
  good = up,
  children,
  className,
}: {
  up: boolean;
  /** Less of a bad thing is good news. */
  good?: boolean;
  children: ReactNode;
  className?: string;
}) {
  const Arrow = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center gap-0.5 rounded-full px-1.5 text-xs font-medium tabular",
        good ? tones.good : tones.critical,
        className,
      )}
    >
      <Arrow className="size-3" aria-hidden />
      {children}
    </span>
  );
}

/** How many. The ones that wait for this person stand out. */
export function Count({ children, strong, className }: { children: ReactNode; strong?: boolean; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 min-w-5 items-center justify-center rounded-md px-1.5 text-[12px] font-medium tabular",
        strong ? "bg-primary text-primary-foreground" : "text-muted-foreground",
        className,
      )}
    >
      {children}
    </span>
  );
}

const STATUS_TONE: Record<string, Tone> = {
  active: "good",
  published: "good",
  executed: "good",
  connected: "good",
  replied: "good",
  done: "good",
  achieved: "good",
  ready: "good",
  approved: "accent",
  scheduled: "accent",
  sent: "good",
  practice: "accent",
  pending: "warning",
  needs_review: "warning",
  drafted: "warning",
  draft: "neutral",
  idea: "neutral",
  paused: "neutral",
  queued: "neutral",
  open: "neutral",
  manual: "warning",
  escalated: "critical",
  failed: "critical",
  rejected: "critical",
  blocked: "critical",
  expired: "critical",
  missed: "critical",
  stopped: "neutral",
  revoked: "neutral",
  undone: "neutral",
  cancelled: "neutral",
  closed: "neutral",
  ahead: "good",
  on_track: "good",
  behind: "warning",
  at_risk: "critical",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <Badge tone={STATUS_TONE[status] ?? "neutral"}>
      <span className="inline-block first-letter:uppercase">{status.replace(/_/g, " ")}</span>
    </Badge>
  );
}

const PLATFORM_COLORS: Record<string, string> = {
  instagram: "#b81e88",
  facebook: "#1460c8",
  threads: "#101010",
  tiktok: "#000000",
  youtube: "#c40000",
  linkedin: "#0a5cad",
  x: "#000000",
  bluesky: "#0060c0",
  pinterest: "#c2001d",
  reddit: "#c43500",
  discord: "#4752c4",
  telegram: "#16729f",
  whatsapp: "#0f7a3d",
  newsletter: "#0062c4",
  blog: "#5c5c61",
  email: "#0062c4",
};
const PLATFORM_SHORT: Record<string, string> = {
  instagram: "IG",
  facebook: "FB",
  threads: "Th",
  tiktok: "TT",
  youtube: "YT",
  linkedin: "in",
  x: "X",
  bluesky: "Bs",
  pinterest: "P",
  reddit: "R",
  discord: "D",
  telegram: "TG",
  whatsapp: "WA",
  newsletter: "NL",
  blog: "B",
  email: "@",
};

const PLATFORM_LABELS: Record<string, string> = {
  instagram: "Instagram",
  facebook: "Facebook",
  threads: "Threads",
  tiktok: "TikTok",
  youtube: "YouTube",
  linkedin: "LinkedIn",
  x: "X",
  bluesky: "Bluesky",
  pinterest: "Pinterest",
  reddit: "Reddit",
  discord: "Discord",
  telegram: "Telegram",
  whatsapp: "WhatsApp",
  newsletter: "Newsletter",
  blog: "Blog",
  email: "Email",
};

/** The platform's own spelling ("TikTok", "LinkedIn"), never a naive capitalisation. */
export function platformLabel(key: string): string {
  return PLATFORM_LABELS[key] ?? key.charAt(0).toUpperCase() + key.slice(1);
}

const AI_LABELS: Record<string, string> = {
  api_flag: "Marked as AI on the platform",
  caption_note: "AI note in the caption",
  text: "AI note in the caption",
  manual_toggle: "Turn on the platform's AI label when posting",
};
export function aiLabelText(value: string | undefined): string | null {
  if (!value || value === "none") return null;
  return AI_LABELS[value] ?? value.replace(/_/g, " ");
}

/** A neutral letter mark per platform (no third-party logos). */
export function PlatformMark({ platform, size = 22 }: { platform: string; size?: number }) {
  return (
    <span
      title={platformLabel(platform)}
      role="img"
      className="inline-flex shrink-0 items-center justify-center rounded-[28%] bg-white font-bold ring-1 ring-black/12 tracking-[-0.03em]"
      style={{ width: size, height: size, fontSize: size * 0.46, color: PLATFORM_COLORS[platform] ?? "#5c5c61" }}
      aria-label={platformLabel(platform)}
    >
      {PLATFORM_SHORT[platform] ?? platform.slice(0, 2).toUpperCase()}
    </span>
  );
}

const LEVEL_TONE: Record<string, Tone> = {
  never: "critical",
  draft: "neutral",
  ask_first: "warning",
  run_and_tell: "accent",
  run: "good",
};
export function LevelBadge({ level, label }: { level: string; label?: string }) {
  return (
    <Badge tone={LEVEL_TONE[level] ?? "neutral"}>
      <span className="inline-block first-letter:uppercase">{label ?? level.replace(/_/g, " ")}</span>
    </Badge>
  );
}

/* ------------------------------------------------------------------ Feedback */

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-muted", className)} aria-hidden />;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("size-5 animate-spin text-muted-foreground", className)} aria-label="Loading" />;
}

export function EmptyState({
  icon,
  title,
  body,
  action,
}: {
  icon?: ReactNode;
  title: string;
  body?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      {icon ? (
        <div className="mb-3 flex size-10 items-center justify-center rounded-lg border border-border bg-card text-muted-foreground shadow-xs [&_svg]:size-[18px]">
          {icon}
        </div>
      ) : null}
      <p className="text-[15px] font-semibold tracking-[-0.01em]">{title}</p>
      {body ? <p className="mt-1 max-w-md text-sm text-balance text-muted-foreground">{body}</p> : null}
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="rounded-md border border-border bg-card px-1.5 py-px font-mono text-xs text-muted-foreground">
      {children}
    </kbd>
  );
}

/* ------------------------------------------------------------------ Segmented control & tabs */

/** One of a few choices in a grey track; the chosen one is a white key. For small switches inside a page. */
export function Segmented<T extends string>({
  value,
  onChange,
  options,
  className,
  size = "md",
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: ReactNode }[];
  className?: string;
  size?: "sm" | "md";
}) {
  return (
    <div
      role="tablist"
      className={cn(
        "inline-flex max-w-full overflow-x-auto rounded-lg bg-muted p-[3px] [scrollbar-width:none]",
        className,
      )}
    >
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "shrink-0 rounded-md px-2.5 text-[13px] font-medium whitespace-nowrap text-muted-foreground transition-[background-color,color,box-shadow] duration-150 hover:text-foreground",
            size === "sm" ? "h-[26px] pointer-coarse:h-8" : "h-[30px] px-3 pointer-coarse:h-9",
            value === o.value && "bg-card text-foreground shadow-xs ring-1 ring-border dark:bg-accent",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** The tabs of a page: words on a line, the open one underlined. */
export const tabLine =
  "mb-5 flex max-w-full gap-5 overflow-x-auto shadow-[inset_0_-1px_0_var(--border)] [scrollbar-width:none]";
export const tabWord =
  "relative flex h-10 shrink-0 items-center gap-1.5 text-sm font-medium whitespace-nowrap text-muted-foreground outline-offset-[-3px] transition-colors hover:text-foreground after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:rounded-full pointer-coarse:h-11";
export const tabWordOn = "text-foreground after:bg-foreground";

export function Tabs({
  onValueChange,
  ...props
}: Omit<ComponentProps<typeof TabsBase>, "onValueChange"> & { onValueChange?: (value: string) => void }) {
  return <TabsBase {...props} onValueChange={(v: string | null) => v !== null && onValueChange?.(v)} />;
}
export function TabsList({ className, ...props }: { className?: string; children: ReactNode; "aria-label"?: string }) {
  return <TabsListBase className={cn(tabLine, className)} {...props} />;
}
export function TabsTrigger({ className, ...props }: { value: string; className?: string; children: ReactNode }) {
  return (
    <TabsTab
      className={cn(tabWord, "data-selected:text-foreground data-selected:after:bg-foreground", className)}
      {...props}
    />
  );
}
export const TabsContent = TabsPanel;

/* ------------------------------------------------------------------ Switch */

export function Switch({
  checked,
  onCheckedChange,
  label,
  disabled,
}: {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <SwitchBase
      checked={checked}
      onCheckedChange={(v) => onCheckedChange(v)}
      disabled={disabled}
      aria-label={label}
      className="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition-colors after:absolute after:-inset-2 data-checked:bg-brand data-disabled:opacity-50 data-unchecked:bg-foreground/45 dark:data-unchecked:bg-foreground/35"
    >
      <SwitchThumb className="block size-4 rounded-full bg-white shadow-sm transition-transform duration-200 data-checked:translate-x-4" />
    </SwitchBase>
  );
}

/* ------------------------------------------------------------------ Dialog & sheet */

const closeButton =
  "-mt-1 -me-1.5 flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground pointer-coarse:size-10";
const dim = "bg-black/25 supports-backdrop-filter:backdrop-blur-[2px] dark:bg-black/50";

export function Dialog({
  onOpenChange,
  ...props
}: {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: ReactNode;
}) {
  return <PanelDialog {...props} onOpenChange={(o) => onOpenChange?.(o)} />;
}
export const DialogTrigger = PanelDialogTrigger;
export const DialogClose = PanelDialogClose;

export function DialogContent({
  title,
  description,
  children,
  className,
  wide,
}: {
  title: string;
  description?: ReactNode;
  children: ReactNode;
  className?: string;
  wide?: boolean;
}) {
  return (
    <PanelDialogContent
      overlayClassName={dim}
      className={cn("block rounded-2xl p-5 shadow-lg sm:p-6", wide ? "sm:max-w-2xl" : "sm:max-w-md", className)}
    >
      <div className="mb-4 flex items-start justify-between gap-4">
        <div className="min-w-0">
          <DialogTitle className="text-[17px] leading-6 font-semibold tracking-[-0.015em]">{title}</DialogTitle>
          {description ? <DialogDescription className="mt-1">{description}</DialogDescription> : null}
        </div>
        <PanelDialogClose className={closeButton} aria-label="Close">
          <X className="size-4" />
        </PanelDialogClose>
      </div>
      {children}
    </PanelDialogContent>
  );
}

export function Sheet({
  open,
  onOpenChange,
  title,
  subtitle,
  children,
  footer,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <PanelSheet open={open} onOpenChange={(o) => onOpenChange(o)}>
      <SheetContent
        overlayClassName={dim}
        className="h-auto w-full max-w-xl overflow-hidden ring-1 ring-foreground/10 sm:m-3 sm:rounded-2xl"
      >
        <div className="flex items-start justify-between gap-4 px-5 pt-5 pb-4 hairline-b sm:px-6">
          <div className="min-w-0">
            <SheetTitle className="text-[17px] leading-6 font-semibold tracking-[-0.015em]">{title}</SheetTitle>
            {subtitle ? <SheetDescription className="mt-1 text-[13px]">{subtitle}</SheetDescription> : null}
          </div>
          <SheetClose className={closeButton} aria-label="Close">
            <X className="size-4" />
          </SheetClose>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-5 sm:px-6">{children}</div>
        {footer ? (
          <div className="flex flex-wrap justify-end gap-2 px-5 py-4 shadow-[inset_0_1px_0_var(--border)] sm:px-6">
            {footer}
          </div>
        ) : null}
      </SheetContent>
    </PanelSheet>
  );
}

/* ------------------------------------------------------------------ Meter */

/** How far along, as a ruler: every fifth tick is taller, the filled ones are done. For the one number that matters. */
export function Meter({ value, label, className }: { value: number; label: string; className?: string }) {
  const share = Math.min(Math.max(Number.isFinite(value) ? value : 0, 0), 1);
  const ticks = 46;
  // Something done always shows at least one tick; the last one fills only when it is all done.
  const on = share === 0 ? 0 : share === 1 ? ticks : Math.min(Math.max(Math.round(share * ticks), 1), ticks - 1);
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuenow={Math.round(share * 100)}
      aria-valuemin={0}
      aria-valuemax={100}
      className={cn("flex h-6 items-center gap-[2px]", className)}
    >
      {Array.from({ length: ticks }, (_, i) => (
        <span
          // biome-ignore lint/suspicious/noArrayIndexKey: the ticks only have their place
          key={i}
          aria-hidden
          className={cn(
            "min-w-0 flex-1 rounded-[1.5px]",
            i % 5 === 0 ? "h-full" : "h-[70%]",
            i < on ? "bg-brand" : "bg-accent",
          )}
        />
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ Tooltip */

export function Tip({
  content,
  children,
  side,
}: {
  content: ReactNode;
  children: ReactElement;
  side?: "top" | "right" | "bottom" | "left";
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent side={side} sideOffset={8} className="max-w-xs shadow-md">
        {content}
      </TooltipContent>
    </Tooltip>
  );
}
export function TooltipProvider({ children }: { children: ReactNode }) {
  return <PanelTooltipProvider delayDuration={250}>{children}</PanelTooltipProvider>;
}
