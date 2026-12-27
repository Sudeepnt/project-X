/**
 * In-app confirmations. `await ask({...})` resolves to true/false, or to the typed text when `input` is set
 * (null if cancelled). Replaces window.confirm/prompt, which block the page and can't be styled.
 */
import { useEffect, useId, useState } from "react";
import {
  AlertDialog,
  AlertDialogBackdrop,
  AlertDialogClose,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/panelo/base/alert-dialog";
import { Button, Input } from "./index";

interface AskOptions {
  title: string;
  body?: string;
  confirmLabel?: string;
  /** What the way out is called; "Cancel" reads wrong when the question itself is about cancelling. */
  cancelLabel?: string;
  destructive?: boolean;
  input?: { label: string; placeholder?: string; required?: boolean };
}
type Pending = AskOptions & { resolve: (value: boolean | string | null) => void };

let show: ((p: Pending) => void) | null = null;

export function ask(options: AskOptions & { input: AskOptions["input"] & object }): Promise<string | null>;
export function ask(options: AskOptions): Promise<boolean>;
export function ask(options: AskOptions): Promise<boolean | string | null> {
  return new Promise((resolve) => {
    if (!show) {
      resolve(options.input ? null : false);
      return;
    }
    show({ ...options, resolve });
  });
}

export function ConfirmHost() {
  const [pending, setPending] = useState<Pending | null>(null);
  const [text, setText] = useState("");
  const inputId = useId();
  useEffect(() => {
    show = (p) => {
      setText("");
      setPending(p);
    };
    return () => {
      show = null;
    };
  }, []);
  const close = (value: boolean | string | null) => {
    pending?.resolve(value);
    setPending(null);
  };
  const cancelValue = pending?.input ? null : false;
  const blocked = !!pending?.input?.required && !text.trim();
  return (
    <AlertDialog open={!!pending} onOpenChange={(o) => !o && close(cancelValue)}>
      <AlertDialogBackdrop className="fixed inset-0 z-[60] bg-black/25 transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0 dark:bg-black/50" />
      <AlertDialogContent className="fixed inset-0 z-[60] m-auto h-fit w-[calc(100vw-32px)] max-w-sm rounded-2xl bg-popover p-5 text-popover-foreground shadow-lg ring-1 ring-foreground/10 outline-none transition-[opacity,scale] duration-150 data-ending-style:scale-95 data-ending-style:opacity-0 data-starting-style:scale-95 data-starting-style:opacity-0">
        <AlertDialogTitle className="text-base font-semibold tracking-[-0.015em]">{pending?.title}</AlertDialogTitle>
        {pending?.body ? (
          <AlertDialogDescription className="mt-1.5 text-sm text-muted-foreground">
            {pending.body}
          </AlertDialogDescription>
        ) : (
          <AlertDialogDescription className="sr-only">{pending?.title}</AlertDialogDescription>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!blocked) close(pending?.input ? text.trim() : true);
          }}
        >
          {pending?.input ? (
            <div className="mt-4">
              <label htmlFor={inputId} className="mb-1.5 block text-[13px] font-medium text-foreground/80">
                {pending.input.label}
              </label>
              <Input
                id={inputId}
                autoFocus
                placeholder={pending.input.placeholder}
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </div>
          ) : null}
          <div className="mt-6 flex justify-end gap-2">
            <AlertDialogClose render={<Button />}>{pending?.cancelLabel ?? "Cancel"}</AlertDialogClose>
            <Button
              type="submit"
              variant={pending?.destructive ? "danger" : "primary"}
              disabled={blocked}
              autoFocus={!pending?.input}
            >
              {pending?.confirmLabel ?? "Continue"}
            </Button>
          </div>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  );
}
