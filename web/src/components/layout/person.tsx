/** The person at the foot of the panel: who is signed in, the look (light or dark), and the way out. */
import { ChevronsUpDown, House, LogOut, MessagesSquare, Monitor, Moon, Settings, Store, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { Avatar } from "@/components/ui/marks";
import { Menu, MenuChoice, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/cn";
import { useNavigate } from "@/lib/nav";
import { useMe } from "@/lib/queries";
import { useIsFolded } from "./side";

export function useTheme(): [string, (t: string) => void] {
  const [theme, setTheme] = useState(() => localStorage.getItem("px-theme") ?? "system");
  useEffect(() => {
    const apply = () => {
      const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
      document.documentElement.dataset.theme = dark ? "dark" : "light";
    };
    apply();
    localStorage.setItem("px-theme", theme);
    const mq = matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [theme]);
  return [theme, setTheme];
}

export function PersonMenu({
  bid,
  note,
  side = "top",
  compact,
}: {
  /** The business that is open, on the client side. */
  bid?: string;
  /** What this person is here: "Owner", "Our staff". */
  note?: string;
  side?: "top" | "bottom";
  /** Only the round picture (the header of a phone). */
  compact?: boolean;
}) {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const [theme, setTheme] = useTheme();
  const small = useIsFolded() || compact;
  const logout = async () => {
    await api.post("/api/v1/auth/logout");
    window.location.href = "/login";
  };
  const limited = !!me?.businesses.find((b) => b.id === bid)?.areas?.length;
  return (
    <Menu>
      <MenuTrigger
        aria-label="Your account"
        className={cn(
          "flex min-w-0 items-center gap-2.5 text-start transition-colors hover:bg-muted data-open:bg-muted",
          small ? "rounded-full p-1" : "flex-1 rounded-lg px-1.5 py-1.5",
        )}
      >
        <Avatar name={me?.user?.name} size={32} />
        {small ? null : (
          <>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] leading-[18px] font-medium">{me?.user?.name}</span>
              {note ? <span className="block truncate text-xs leading-4 text-muted-foreground">{note}</span> : null}
            </span>
            <ChevronsUpDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          </>
        )}
      </MenuTrigger>
      <MenuContent side={side} align={compact ? "end" : "start"} sideOffset={8} className="min-w-60">
        <MenuLabel>{me?.user?.email}</MenuLabel>
        {(
          [
            ["light", "Light", Sun],
            ["dark", "Dark", Moon],
            ["system", "Same as this device", Monitor],
          ] as const
        ).map(([t, label, Icon]) => (
          <MenuChoice key={t} checked={theme === t} onChoose={() => setTheme(t)}>
            <Icon aria-hidden />
            {label}
          </MenuChoice>
        ))}
        <MenuSeparator />
        {bid && !limited ? (
          <MenuItem onSelect={() => navigate({ to: `/b/${bid}/settings` as string })}>
            <Settings aria-hidden /> Settings
          </MenuItem>
        ) : null}
        {bid ? (
          <MenuItem
            onSelect={() => {
              // Which screen they came from, so "this is broken" says where.
              const from = window.location.pathname.replace(`/b/${bid}`, "") || "/";
              navigate({
                to: `/b/${bid}/ask-us` as string,
                search: (from.startsWith("/ask-us") ? {} : { from }) as never,
              });
            }}
          >
            <MessagesSquare aria-hidden /> Contact {BRAND.name}
          </MenuItem>
        ) : null}
        {bid && me?.user?.desk ? (
          <MenuItem onSelect={() => navigate({ to: "/desk" as string })}>
            <Store aria-hidden /> {BRAND.desk}
          </MenuItem>
        ) : null}
        {!bid && me?.businesses.length ? (
          <MenuItem onSelect={() => navigate({ to: "/" as string })}>
            <House aria-hidden /> My business
          </MenuItem>
        ) : null}
        <MenuItem onSelect={logout}>
          <LogOut aria-hidden /> Sign out
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
