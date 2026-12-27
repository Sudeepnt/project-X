import type * as React from "react";
import {
  ProgressIndicator,
  ProgressLabel,
  Progress as ProgressPrimitive,
  ProgressTrack,
} from "@/components/panelo/base/progress";
import type { WithNodeChildren } from "@/components/panelo/lib/slot";
import { cn } from "@/lib/cn";

function Progress({ className, children, ...props }: WithNodeChildren<React.ComponentProps<typeof ProgressPrimitive>>) {
  return (
    <ProgressPrimitive className={cn("w-full", className)} {...props}>
      {children}
      <ProgressTrack className="bg-muted relative h-2 w-full overflow-hidden rounded-full">
        <ProgressIndicator className="bg-primary h-full transition-[width] data-indeterminate:w-full data-indeterminate:animate-pulse" />
      </ProgressTrack>
    </ProgressPrimitive>
  );
}

export { Progress, ProgressLabel };
