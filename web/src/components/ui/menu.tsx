/** The small menu a button opens. Panelo's, with room for a finger on a touch screen. */
import { Check } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { MenuCheckboxItem, MenuItemIndicator } from "@/components/panelo/base/menu";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/panelo/ui/dropdown-menu";
import { cn } from "@/lib/cn";

const row =
  "min-h-8 gap-2.5 px-2.5 data-highlighted:bg-accent pointer-coarse:min-h-11 [&_svg:not([class*='size-'])]:size-4";

export const Menu = DropdownMenu;
export const MenuTrigger = DropdownMenuTrigger;
export const MenuSeparator = DropdownMenuSeparator;

export function MenuContent({ className, ...props }: ComponentProps<typeof DropdownMenuContent>) {
  return (
    <DropdownMenuContent
      className={cn("max-w-[calc(100vw-24px)] min-w-48 rounded-xl shadow-lg", className)}
      {...props}
    />
  );
}

export function MenuItem({
  className,
  danger,
  ...props
}: ComponentProps<typeof DropdownMenuItem> & { /** It takes something away. */ danger?: boolean }) {
  return <DropdownMenuItem variant={danger ? "destructive" : "default"} className={cn(row, className)} {...props} />;
}

/** One of a few choices; the one that holds has a tick. */
export function MenuChoice({
  checked,
  onChoose,
  children,
}: {
  checked: boolean;
  onChoose: () => void;
  children: ReactNode;
}) {
  return (
    <MenuCheckboxItem
      value=""
      checked={checked}
      onCheckedChange={onChoose}
      className={cn(
        "relative flex cursor-default items-center rounded-md py-1.5 text-sm outline-hidden select-none [&>svg]:text-muted-foreground",
        row,
      )}
    >
      {children}
      <MenuItemIndicator className="ms-auto">
        <Check className="size-4" aria-hidden />
      </MenuItemIndicator>
    </MenuCheckboxItem>
  );
}

export function MenuLabel({ className, ...props }: ComponentProps<typeof DropdownMenuLabel>) {
  return <DropdownMenuLabel className={cn("px-2.5 text-xs", className)} {...props} />;
}
