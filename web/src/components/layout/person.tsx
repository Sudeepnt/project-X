/** The person at the foot of the panel: who is signed in, the look (light or dark), and the way out. */
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { CheckCircle2, ChevronsUpDown, House, LogOut, Monitor, Moon, Settings, Store, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/cn";
import { useNavigate } from "@/lib/nav";
import { useMe } from "@/lib/queries";
import { Avatar, useIsFolded } from "./side";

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

export const menuItem =
  "flex min-h-9 cursor-default items-center gap-2.5 rounded-[9px] px-2.5 py-1.5 text-[14px] outline-none data-[highlighted]:bg-fill-2 pointer-coarse:min-h-11 [&>svg]:text-muted";
export const menuPanel =
  "z-50 rounded-[15px] bg-elevated p-1.5 shadow-[var(--shadow-lg)] ring-1 ring-hairline animate-in";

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
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label="Your account"
        className={cn(
          "flex min-w-0 items-center gap-3 text-start transition-colors hover:bg-fill-2",
          small ? "rounded-full p-1" : "flex-1 rounded-control px-2 py-1.5",
        )}
      >
        <Avatar name={me?.user?.name} size={small ? 32 : 36} />
        {small ? null : (
          <>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[14.5px] leading-snug font-medium">{me?.user?.name}</span>
              {note ? <span className="block truncate text-[12.5px] leading-snug text-muted">{note}</span> : null}
            </span>
            <ChevronsUpDown className="size-4 shrink-0 text-faint" aria-hidden />
          </>
        )}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          side={side}
          align={compact ? "end" : "start"}
          sideOffset={8}
          className={cn(menuPanel, "min-w-60")}
        >
          <div className="px-2.5 py-2 text-[13px] text-muted">{me?.user?.email}</div>
          {(
            [
              ["light", "Light", Sun],
              ["dark", "Dark", Moon],
              ["system", "Same as this device", Monitor],
            ] as const
          ).map(([t, label, Icon]) => (
            <DropdownMenu.CheckboxItem
              key={t}
              checked={theme === t}
              onCheckedChange={() => setTheme(t)}
              className={menuItem}
            >
              <Icon className="size-[17px]" aria-hidden />
              <span className="flex-1">{label}</span>
              <DropdownMenu.ItemIndicator>
                <CheckCircle2 className="size-[17px] text-text" aria-hidden />
              </DropdownMenu.ItemIndicator>
            </DropdownMenu.CheckboxItem>
          ))}
          <DropdownMenu.Separator className="my-1.5 h-px bg-hairline" />
          {bid && !limited ? (
            <DropdownMenu.Item onSelect={() => navigate({ to: `/b/${bid}/settings` as string })} className={menuItem}>
              <Settings className="size-[17px]" aria-hidden /> Settings
            </DropdownMenu.Item>
          ) : null}
          {bid && me?.user?.desk ? (
            <DropdownMenu.Item onSelect={() => navigate({ to: "/desk" as string })} className={menuItem}>
              <Store className="size-[17px]" aria-hidden /> {BRAND.desk}
            </DropdownMenu.Item>
          ) : null}
          {!bid && me?.businesses.length ? (
            <DropdownMenu.Item onSelect={() => navigate({ to: "/" as string })} className={menuItem}>
              <House className="size-[17px]" aria-hidden /> My business
            </DropdownMenu.Item>
          ) : null}
          <DropdownMenu.Item onSelect={logout} className={menuItem}>
            <LogOut className="size-[17px]" aria-hidden /> Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
