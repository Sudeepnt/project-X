import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { CheckCircle2, Eye, EyeOff } from "lucide-react";
import { type ComponentProps, type FormEvent, type ReactNode, useEffect, useState } from "react";
import { Halftone } from "@/components/halftone";
import { Mark } from "@/components/layout/side";
import { Button, Field, Input } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/cn";
import { useMe } from "@/lib/queries";

/** What happens after the first form, beside it, so nobody wonders how long this takes. */
const STEPS = ["Make your account", "Tell us about your business", "Say yes to your first plan"];

function AuthLayout({
  title,
  subtitle,
  children,
  footer,
  steps,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  steps?: boolean;
}) {
  const name = (
    <span className="flex items-center gap-2.5">
      <Mark>
        <img src="/favicon.svg" alt="" className="size-5 invert dark:invert-0" />
      </Mark>
      <span className="text-lg font-semibold tracking-[-0.015em]">{BRAND.name}</span>
    </span>
  );
  return (
    <main className="grid min-h-dvh bg-background lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div className="relative hidden p-3 lg:block">
        <div className="sticky top-3 flex h-[calc(100dvh-24px)] min-h-[560px] flex-col items-center justify-center overflow-hidden rounded-2xl bg-[radial-gradient(120%_85%_at_50%_0%,#8b93ff_0%,#4a4fd0_36%,#23254f_70%,#0e0f1c_100%)] px-10 text-center text-white">
          <Halftone className="absolute inset-x-0 bottom-0 h-[34%] w-full opacity-15" />
          <div className="relative flex flex-col items-center">
            <p className="flex items-center gap-2 text-lg font-medium">
              <img src="/favicon.svg" alt="" className="size-6 invert" />
              {BRAND.name}
            </p>
            <p className="mt-5 max-w-[12em] font-display text-balance text-[clamp(30px,3vw,42px)] leading-[1.1] font-medium tracking-[-0.022em]">
              Your business, run for you. You say yes or no.
            </p>
            {steps ? (
              <ol className="mt-9 w-[300px] space-y-2.5 text-start text-sm">
                {STEPS.map((s, i) => (
                  <li
                    key={s}
                    aria-current={i === 0 ? "step" : undefined}
                    className={cn(
                      "flex h-12 items-center gap-3 rounded-xl px-4",
                      i === 0 ? "bg-white font-medium text-[#17171c]" : "bg-white/12 text-white/85",
                    )}
                  >
                    <span
                      className={cn(
                        "flex size-5 items-center justify-center rounded-full text-[11px] font-semibold tabular",
                        i === 0 ? "bg-[#17171c] text-white" : "bg-white/20",
                      )}
                    >
                      {i + 1}
                    </span>
                    {s}
                  </li>
                ))}
              </ol>
            ) : null}
          </div>
        </div>
      </div>
      <div className="flex flex-col items-center justify-center px-5 py-12 sm:px-8">
        <div className="w-full max-w-[400px] animate-in">
          <div className="mb-10 lg:hidden">{name}</div>
          <div className="lg:text-center">
            <h1 className="text-2xl leading-8 font-semibold tracking-[-0.02em]">{title}</h1>
            {subtitle ? <p className="mt-1.5 text-sm text-muted-foreground">{subtitle}</p> : null}
          </div>
          <div className="mt-8">{children}</div>
          {footer ? <div className="mt-7 text-center text-sm text-muted-foreground">{footer}</div> : null}
        </div>
      </div>
    </main>
  );
}

/** A password that can be looked at while typing it. */
function PasswordInput(props: ComponentProps<typeof Input>) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? Eye : EyeOff;
  return (
    <div className="relative">
      <Input {...props} type={shown ? "text" : "password"} className="pe-11" />
      <button
        type="button"
        aria-label={shown ? "Hide the password" : "Show the password"}
        className="absolute inset-y-0 end-0 flex w-10 items-center justify-center rounded-e-lg text-muted-foreground hover:text-foreground"
        onClick={() => setShown(!shown)}
      >
        <Icon className="size-4" aria-hidden />
      </button>
    </div>
  );
}

function useNext(): string {
  const search = useSearch({ strict: false }) as { next?: string };
  const next = search.next ?? "/";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

function FormError({ error }: { error: string | null }) {
  return error ? (
    <p role="alert" className="rounded-lg bg-destructive/10 px-3.5 py-2.5 text-[13px] text-destructive">
      {error}
    </p>
  ) : null;
}

export function Login() {
  const next = useNext();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/v1/auth/login", { email, password });
      await qc.invalidateQueries();
      window.location.assign(next);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };
  return (
    <AuthLayout
      title="Sign in"
      subtitle="Welcome back."
      footer={
        <>
          New here?{" "}
          <Link to="/signup" search={{ next }} className="font-medium text-link">
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          {(id) => (
            <Input
              id={id}
              type="email"
              autoComplete="email"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Field label="Password">
          {(id) => (
            <PasswordInput
              id={id}
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <FormError error={error} />
        <Button type="submit" variant="primary" size="lg" className="w-full justify-center" loading={busy}>
          Sign in
        </Button>
        <div className="text-center">
          <Link to="/forgot-password" className="text-[13px] text-link">
            Forgot password?
          </Link>
        </div>
      </form>
    </AuthLayout>
  );
}

export function Signup() {
  const next = useNext();
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/v1/auth/signup", form);
      window.location.assign(next === "/" ? "/onboarding" : next);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [k]: e.target.value });
  return (
    <AuthLayout
      title="Create your account"
      subtitle="Run your growth on autopilot, with you in charge."
      steps
      footer={
        <>
          Already have an account?{" "}
          <Link to="/login" search={{ next }} className="font-medium text-link">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <Field label="Your name">
          {(id) => <Input id={id} autoComplete="name" required autoFocus value={form.name} onChange={set("name")} />}
        </Field>
        <Field label="Email">
          {(id) => (
            <Input id={id} type="email" autoComplete="email" required value={form.email} onChange={set("email")} />
          )}
        </Field>
        <Field label="Password" hint="At least 10 characters.">
          {(id) => (
            <PasswordInput
              id={id}
              autoComplete="new-password"
              minLength={10}
              required
              value={form.password}
              onChange={set("password")}
            />
          )}
        </Field>
        <FormError error={error} />
        <Button type="submit" variant="primary" size="lg" className="w-full justify-center" loading={busy}>
          Create account
        </Button>
        <p className="text-center text-xs text-muted-foreground">
          By continuing you agree to the terms and privacy policy.
        </p>
      </form>
    </AuthLayout>
  );
}

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post("/api/v1/auth/password/forgot", { email });
      setSent(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthLayout
      title="Reset your password"
      footer={
        <Link to="/login" className="text-link">
          Back to sign in
        </Link>
      }
    >
      {sent ? (
        <p className="flex gap-2 text-sm text-foreground/80">
          <CheckCircle2 className="size-5 shrink-0 text-success" />
          If an account exists for {email}, a reset link is on its way.
        </p>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <Field label="Email">
            {(id) => (
              <Input id={id} type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
            )}
          </Field>
          <FormError error={error} />
          <Button type="submit" variant="primary" size="lg" className="w-full justify-center" loading={busy}>
            Send reset link
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function ResetPassword() {
  const { token } = useSearch({ strict: false }) as { token?: string };
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post("/api/v1/auth/password/reset", { token, password });
      navigate({ to: "/login" });
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };
  return (
    <AuthLayout title="Choose a new password">
      <form onSubmit={submit} className="space-y-4">
        <Field label="New password" hint="At least 10 characters.">
          {(id) => (
            <PasswordInput
              id={id}
              autoComplete="new-password"
              minLength={10}
              required
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <FormError error={error ?? (!token ? "This link is missing its token. Request a new one." : null)} />
        <Button
          type="submit"
          variant="primary"
          size="lg"
          className="w-full justify-center"
          loading={busy}
          disabled={!token}
        >
          Save password
        </Button>
      </form>
    </AuthLayout>
  );
}

export function VerifyEmail() {
  const { token } = useSearch({ strict: false }) as { token?: string };
  const [state, setState] = useState<"working" | "done" | "error">("working");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!token) {
      setState("error");
      setError("This link is missing its token.");
      return;
    }
    api
      .post("/api/v1/auth/verify-email", { token })
      .then(() => setState("done"))
      .catch((e) => {
        setState("error");
        setError(errorMessage(e));
      });
  }, [token]);
  return (
    <AuthLayout title={state === "done" ? "Email confirmed" : state === "error" ? "Link not valid" : "Confirming…"}>
      {state === "done" ? (
        <Link to="/">
          <Button variant="primary" size="lg" className="w-full justify-center">
            Continue
          </Button>
        </Link>
      ) : null}
      {state === "error" ? <FormError error={error} /> : null}
    </AuthLayout>
  );
}

export function AcceptInvite() {
  const { token } = useSearch({ strict: false }) as { token?: string };
  const { data: me, isLoading } = useMe();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const here = `/invite?token=${encodeURIComponent(token ?? "")}`;
  const accept = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ business_id: string }>("/api/v1/auth/invites/accept", { token });
      window.location.assign(r?.business_id ? `/b/${r.business_id}/today` : "/");
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };
  return (
    <AuthLayout title="You're invited" subtitle="Join the team on Project X.">
      {isLoading ? null : me?.user ? (
        <div className="space-y-4">
          <p className="text-sm text-foreground/80">
            Signed in as <b>{me.user.email}</b>.
          </p>
          <FormError error={error} />
          <Button variant="primary" size="lg" className="w-full justify-center" loading={busy} onClick={accept}>
            Accept invitation
          </Button>
        </div>
      ) : (
        <div className="space-y-2">
          <Link to="/signup" search={{ next: here }}>
            <Button variant="primary" size="lg" className="w-full justify-center">
              Create an account
            </Button>
          </Link>
          <Link to="/login" search={{ next: here }}>
            <Button size="lg" className="w-full justify-center">
              I have an account
            </Button>
          </Link>
        </div>
      )}
    </AuthLayout>
  );
}
