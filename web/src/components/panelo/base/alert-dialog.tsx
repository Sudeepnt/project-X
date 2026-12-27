import { AlertDialog as Base } from "@base-ui/react/alert-dialog";
import * as React from "react";

type Container = Base.Portal.Props["container"];

const Ctx = React.createContext<{ present: boolean; container?: Container }>({ present: false });

// Base UI's root runs controlled so the backdrop and content know when it's mounted (open, or animating out).
function usePresence<D extends { isCanceled: boolean }>(
  open: boolean | undefined,
  defaultOpen: boolean | undefined,
  onOpenChange?: (open: boolean, details: D) => void,
  onOpenChangeComplete?: (open: boolean) => void,
) {
  const [own, setOwn] = React.useState(defaultOpen ?? false);
  const current = open ?? own;
  const [present, setPresent] = React.useState(current);
  if (current && !present) setPresent(true);
  return {
    open: current,
    present,
    onOpenChange(next: boolean, details: D) {
      onOpenChange?.(next, details);
      if (!details.isCanceled) setOwn(next);
    },
    onOpenChangeComplete(next: boolean) {
      if (!next) setPresent(false);
      onOpenChangeComplete?.(next);
    },
  };
}

// Changed for Project X: popups go to the end of the page (Base UI's own way), not into a span in place. Our colours
// are on the page itself, so nothing is lost, and no scrolling or clipped box around the trigger can cut them.
function InPlace({ children }: { when: boolean; children: (container: undefined) => React.ReactNode }) {
  return <>{children(undefined)}</>;
}

// asChild hands a non-button element to `render`; Base UI then adds button semantics.
const isButton = (render: unknown) =>
  !(React.isValidElement(render) && typeof render.type === "string" && render.type !== "button");

type AlertDialogProps = Base.Root.Props & {
  container?: Container;
  // Agent-only (keeps agent approval prompts usable over the modal); Base UI has no equivalent.
  persistentElements?: (string | Element)[] | (() => Element[]);
};

function AlertDialog({
  container,
  persistentElements: _persistentElements,
  open,
  defaultOpen,
  onOpenChange,
  onOpenChangeComplete,
  ...props
}: AlertDialogProps) {
  const state = usePresence(open, defaultOpen, onOpenChange, onOpenChangeComplete);
  return (
    <Ctx.Provider value={{ present: state.present, container }}>
      <Base.Root
        {...props}
        open={state.open}
        onOpenChange={state.onOpenChange}
        onOpenChangeComplete={state.onOpenChangeComplete}
      />
    </Ctx.Provider>
  );
}

function AlertDialogTrigger({ nativeButton, render, ...props }: Base.Trigger.Props) {
  return (
    <Base.Trigger
      data-slot="alert-dialog-trigger"
      nativeButton={nativeButton ?? isButton(render)}
      render={render}
      {...props}
    />
  );
}

// Base UI keeps its backdrop in the page, hidden, while closed; UI SDK's is there only while the dialog is.
function AlertDialogBackdrop(props: Base.Backdrop.Props) {
  return (
    <Base.Portal>
      <Base.Backdrop data-slot="alert-dialog-backdrop" {...props} />
    </Base.Portal>
  );
}

type AlertDialogContentProps = Base.Popup.Props & { container?: Container; keepMounted?: boolean };

function AlertDialogContent({ container, keepMounted, ...props }: AlertDialogContentProps) {
  const ctx = React.useContext(Ctx);
  const target = container ?? ctx.container;
  return (
    <InPlace when={!target && (ctx.present || !!keepMounted)}>
      {(host) => (
        <Base.Portal container={target ?? host} keepMounted={keepMounted}>
          <Base.Popup data-slot="alert-dialog-content" {...props} />
        </Base.Portal>
      )}
    </InPlace>
  );
}

function AlertDialogTitle(props: Base.Title.Props) {
  return <Base.Title data-slot="alert-dialog-title" {...props} />;
}

function AlertDialogDescription(props: Base.Description.Props) {
  return <Base.Description data-slot="alert-dialog-description" {...props} />;
}

function AlertDialogClose({ nativeButton, render, ...props }: Base.Close.Props) {
  return (
    <Base.Close
      data-slot="alert-dialog-close"
      nativeButton={nativeButton ?? isButton(render)}
      render={render}
      {...props}
    />
  );
}

export type { AlertDialogContentProps, AlertDialogProps };
export {
  AlertDialog,
  AlertDialogBackdrop,
  AlertDialogClose,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  AlertDialogTrigger,
};
