import type * as React from "react";
import {
  DialogBackdrop,
  DialogClose as DialogClosePrimitive,
  DialogContent as DialogContentPrimitive,
  DialogDescription as DialogDescriptionPrimitive,
  Dialog as DialogPrimitive,
  DialogTitle as DialogTitlePrimitive,
  DialogTrigger as DialogTriggerPrimitive,
} from "@/components/panelo/base/dialog";
import { slot } from "@/components/panelo/lib/slot";
import { cn } from "@/lib/cn";

// An agent's approval prompt (`data-agent-approval`) stays usable over a modal, so a person can approve
// the step that's waiting on this dialog without the press closing it.
function Dialog({
  persistentElements = ["[data-agent-approval]"],
  ...props
}: React.ComponentProps<typeof DialogPrimitive>) {
  return <DialogPrimitive persistentElements={persistentElements} {...props} />;
}

// These dialogs need no portal; kept so existing call sites still compile.
function DialogPortal({ children }: { children?: React.ReactNode }) {
  return <>{children}</>;
}

function DialogTrigger({
  asChild,
  children,
  ...props
}: React.ComponentProps<typeof DialogTriggerPrimitive> & { asChild?: boolean }) {
  return <DialogTriggerPrimitive {...props} {...slot(asChild, children)} />;
}

function DialogClose({
  asChild,
  children,
  ...props
}: React.ComponentProps<typeof DialogClosePrimitive> & { asChild?: boolean }) {
  return <DialogClosePrimitive {...props} {...slot(asChild, children)} />;
}

// `data-closed:opacity-0` on the backdrop and the content: UI SDK drops `data-ending-style` two frames after a part's
// own exit ends, but keeps the popup shown until the slower part (backdrop or content) finishes. Without the closed
// floor, the faster part fades back in for those frames and the dialog closes, reopens and closes.
function DialogOverlay({ className, ...props }: React.ComponentProps<typeof DialogBackdrop>) {
  return (
    <DialogBackdrop
      className={cn(
        "fixed inset-0 z-50 bg-black/10 supports-backdrop-filter:backdrop-blur-xs transition-opacity duration-200 data-closed:opacity-0 data-ending-style:opacity-0 data-starting-style:opacity-0",
        className,
      )}
      {...props}
    />
  );
}

// `overlayClassName` styles the backdrop, as on SheetContent (e.g. a plain dim instead of the blur).
function DialogContent({
  className,
  overlayClassName,
  children,
  ...props
}: React.ComponentProps<typeof DialogContentPrimitive> & { overlayClassName?: string }) {
  return (
    <>
      <DialogOverlay className={overlayClassName} />
      <DialogContentPrimitive
        className={cn(
          "bg-popover text-popover-foreground fixed inset-0 z-50 m-auto grid h-fit max-h-[calc(100dvh-2rem)] w-full max-w-[calc(100%-2rem)] gap-4 overflow-y-auto rounded-xl p-6 ring-1 ring-foreground/10 outline-none transition-[opacity,scale] duration-200 data-closed:opacity-0 data-ending-style:scale-95 data-ending-style:opacity-0 data-starting-style:scale-95 data-starting-style:opacity-0 sm:max-w-lg",
          className,
        )}
        {...props}
      >
        {children}
      </DialogContentPrimitive>
    </>
  );
}

function DialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-header"
      className={cn("flex flex-col gap-2 text-center sm:text-left", className)}
      {...props}
    />
  );
}

function DialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-footer"
      className={cn("flex flex-col-reverse gap-2 sm:flex-row sm:justify-end", className)}
      {...props}
    />
  );
}

function DialogTitle({ className, ...props }: React.ComponentProps<typeof DialogTitlePrimitive>) {
  return <DialogTitlePrimitive className={cn("text-lg font-medium leading-none", className)} {...props} />;
}

function DialogDescription({ className, ...props }: React.ComponentProps<typeof DialogDescriptionPrimitive>) {
  return <DialogDescriptionPrimitive className={cn("text-muted-foreground text-sm", className)} {...props} />;
}

export {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogOverlay,
  DialogPortal,
  DialogTitle,
  DialogTrigger,
};
