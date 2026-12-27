import { type ErrorComponentProps, Link, useRouter } from "@tanstack/react-router";
import { useEffect } from "react";
import { Button } from "@/components/ui";
import { errorMessage, isAway } from "@/lib/api";

export function NotFound() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center px-6 text-center">
      <p className="eyebrow text-muted-foreground">404</p>
      <h1 className="mt-2 font-display text-[34px] leading-tight font-semibold tracking-[-0.022em]">
        This page doesn't exist.
      </h1>
      <p className="mt-2 text-muted-foreground">The link may be old, or the page was moved.</p>
      <Link to="/" className="mt-6">
        <Button variant="primary">Go to your home</Button>
      </Link>
    </div>
  );
}

/** A page's own code has a new address after an update; a tab opened before it must load afresh to find it. */
const isOldTab = (e: unknown) =>
  e instanceof Error && /dynamically imported module|importing a module script|unable to preload/i.test(e.message);
const RELOADED = "px-reloaded-at";

export function RouteError({ error, reset }: ErrorComponentProps) {
  const router = useRouter();
  const away = isAway(error);
  const old = isOldTab(error);
  useEffect(() => {
    if (!away) return;
    const timer = setInterval(() => void router.invalidate(), 4000);
    return () => clearInterval(timer);
  }, [away, router]);
  useEffect(() => {
    if (!old || Date.now() - Number(sessionStorage.getItem(RELOADED) ?? 0) < 60_000) return; // once, not in circles
    sessionStorage.setItem(RELOADED, String(Date.now()));
    window.location.reload();
  }, [old]);
  if (away)
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center px-6 text-center" role="status">
        <h1 className="font-display text-[30px] leading-tight font-semibold tracking-[-0.022em]">
          {navigator.onLine === false ? "You are offline." : "Back in a moment."}
        </h1>
        <p className="mt-2 max-w-md text-muted-foreground">
          {navigator.onLine === false
            ? "This page opens by itself when your connection is back."
            : "We can't be reached right now. This page keeps trying and opens by itself."}
        </p>
      </div>
    );
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center px-6 text-center">
      <h1 className="font-display text-[30px] leading-tight font-semibold tracking-[-0.022em]">
        Something went wrong.
      </h1>
      <p className="mt-2 max-w-md text-muted-foreground">
        {old ? "We were updated while this page was open. Load it again." : errorMessage(error)}
      </p>
      <div className="mt-6 flex gap-2">
        <Button
          onClick={() => {
            reset();
            void router.invalidate();
          }}
        >
          Try again
        </Button>
        <Button variant="primary" onClick={() => window.location.assign("/")}>
          Go home
        </Button>
      </div>
    </div>
  );
}

const SKELETON_KEYS = ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"];

/** Shared loading/error wrapper for a query result. */
export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy>
      {SKELETON_KEYS.slice(0, rows).map((k) => (
        <div
          key={k}
          className="h-20 rounded-xl bg-muted [animation:px-shimmer_1.6s_linear_infinite] bg-[linear-gradient(90deg,var(--muted)_0%,var(--accent)_50%,var(--muted)_100%)] bg-[length:200%_100%]"
        />
      ))}
    </div>
  );
}

export function LoadError({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <div className="rounded-xl bg-destructive/10 px-5 py-4 text-sm text-destructive">
      {errorMessage(error)}
      {retry ? (
        <button type="button" onClick={retry} className="ms-3 font-medium underline">
          Retry
        </button>
      ) : null}
    </div>
  );
}
