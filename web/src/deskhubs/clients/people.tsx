/** Staff choose who looks after a business and who steps in. */
import { useEffect, useState } from "react";
import { FormSheet, Loaded } from "@/components/kit";
import { Field, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/queries";
import type { Client, Operator } from "./types";
import { CLIENTS, ROUND } from "./words";

export function PeopleSheet({ c, open, onClose }: { c: Client; open: boolean; onClose: () => void }) {
  const team = useApi<{ operators: Operator[] }>("/api/v1/bench/operators", { enabled: open });
  const now = { primary: c.primary?.operator_id ?? "", backup: c.backup?.operator_id ?? "" };
  const [pick, setPick] = useState(now);
  // biome-ignore lint/correctness/useExhaustiveDependencies: start from what is saved each time the sheet opens
  useEffect(() => {
    if (open) setPick(now);
  }, [open]);
  const changed = (["primary", "backup"] as const).filter((r) => pick[r] !== now[r]);
  const same = !!pick.primary && pick.primary === pick.backup;
  // Each place is saved on its own and nobody may hold both, so the one being freed goes first.
  if (pick.primary === now.backup) changed.reverse();
  const swap = changed.length === 2 && pick.primary === now.backup && pick.backup === now.primary;
  const wrong = same ? "Choose two different people" : null;
  const save = useAction(
    async () => {
      // Someone taken off, or two people trading places: the old place is emptied before anyone new sits in it.
      for (const role of changed)
        if (!pick[role] || (swap && role === "backup"))
          await api.delete(`/api/v1/bench/assignments/${c.business_id}/${role}`);
      for (const role of changed.filter((x) => pick[x]))
        await api.put("/api/v1/bench/assignments", {
          business_id: c.business_id,
          operator_id: pick[role],
          role,
        });
    },
    { invalidate: [CLIENTS, ROUND, "/api/v1/bench/operators"], success: "Saved", onSuccess: onClose },
  );
  const field = (role: "primary" | "backup", label: string, people: Operator[], hint?: string) => (
    <Field label={label} hint={hint} error={role === "backup" ? wrong : null}>
      {(id) => (
        <Select id={id} value={pick[role]} onChange={(e) => setPick({ ...pick, [role]: e.target.value })}>
          <option value="">Nobody</option>
          {people
            .filter((p) => p.status === "active" || p.operator_id === now[role])
            .map((p) => (
              <option key={p.operator_id} value={p.operator_id}>
                {p.status === "active"
                  ? `${p.display_name} (looks after ${p.businesses} of ${p.capacity})`
                  : `${p.display_name} (away)`}
              </option>
            ))}
        </Select>
      )}
    </Field>
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={`Who looks after ${c.name}`}
      subtitle="They see its work first and can read this page. Someone who is replaced stops seeing it at once."
      submit="Save"
      pending={save.isPending}
      disabled={!changed.length || !!wrong}
      onSubmit={() => save.mutate()}
    >
      <Loaded query={team} rows={2}>
        {({ operators }) => (
          <div className="space-y-4">
            {field("primary", "Looks after it", operators)}
            {field("backup", "Steps in when they're away", operators, "Work that has waited a while goes to them.")}
          </div>
        )}
      </Loaded>
    </FormSheet>
  );
}
