/** Adding something to the list, or correcting what is there. */
import { useState } from "react";
import { FormSheet } from "@/components/kit";
import { Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { refresh } from "./data";
import type { Item } from "./types";
import { KINDS, SIZES } from "./words";

export const itemPaths = ["/product/items", "/product/bugs"];

export function ItemForm({
  bid,
  item,
  problem,
  onClose,
}: {
  bid: string;
  /** Changing one that exists. */
  item?: Item;
  /** A new one that is a problem. */
  problem?: boolean;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(item?.title ?? "");
  const [kind, setKind] = useState(item?.kind ?? (problem ? "bug" : "feature"));
  const [description, setDescription] = useState(item?.description ?? "");
  const [effort, setEffort] = useState(item?.effort ?? 3);
  const values = { title: title.trim(), kind, description: description.trim(), effort };
  const save = useAction(
    () =>
      item
        ? api.patch<Item>(bpath(bid, `/product/items/${item.id}`), values)
        : api.post<Item>(bpath(bid, "/product/items"), values),
    {
      invalidate: refresh(bid, ...itemPaths),
      success: item ? "Saved" : problem ? "Problem added. It has a date to fix it by." : "Added to the list",
      onSuccess: onClose,
    },
  );
  const known = KINDS.some((k) => k.value === kind);
  return (
    <FormSheet
      open
      onClose={onClose}
      title={item ? "Change this" : problem ? "Report a problem" : "Add an idea"}
      subtitle={
        item
          ? undefined
          : problem
            ? "Something customers get from you that is not right."
            : "A new service, a change to what you offer, or a job that needs doing."
      }
      submit={item ? "Save changes" : problem ? "Add problem" : "Add to the list"}
      pending={save.isPending}
      disabled={!values.title}
      onSubmit={() => save.mutate()}
    >
      <Field
        label={problem ? "What is wrong?" : "In a few words"}
        hint={problem ? "For example: Orders with a gift note arrive without it." : "For example: Saturday delivery."}
      >
        {(id) => <Input id={id} value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      {problem ? null : (
        <Field label="What kind of thing is it?">
          {(id) => (
            <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
              {known ? null : <option value={kind}>{kind}</option>}
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <Field
        label="More about it"
        hint="Optional. What it is for, who it helps, anything the person doing it should know."
      >
        {(id) => (
          <Textarea
            id={id}
            className="min-h-32"
            maxLength={10000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        )}
      </Field>
      <Field label="How big is the job?" hint="A guess is fine. Smaller jobs that many people want come first.">
        {(id) => (
          <Select id={id} value={effort} onChange={(e) => setEffort(Number(e.target.value))}>
            {SIZES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}
