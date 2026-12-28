/**
 * The world outside, for our own people: new tools, prices and rules that touch the work our clients sell. Say what
 * is right, leave out what isn't, add what you heard about, and see where we look.
 */
import { Globe, Plus } from "lucide-react";
import { useState } from "react";
import { HubPage } from "@/components/kit";
import { Button, Card, EmptyState, PageHeader } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useApi } from "@/lib/queries";
import { ItemList } from "./items";
import { ItemSheet, type Open } from "./sheet";
import { type Items, WORLD } from "./types";
import { Where } from "./where";

const TITLE = "World outside";

export function Page() {
  const [open, setOpen] = useState<Open>(null);
  const list = useApi<Items>(`${WORLD}?show=new`);
  if (list.error instanceof ApiError && list.error.status === 403)
    return (
      <div>
        <PageHeader title={TITLE} />
        <Card>
          <EmptyState
            icon={<Globe className="size-6" />}
            title="This is for people on the desk"
            body="Once you look after a business, you can see here what is new about the work it sells."
          />
        </Card>
      </div>
    );
  const n = list.data?.counts;
  return (
    <>
      <HubPage
        title={TITLE}
        subtitle="New tools, prices and rules that touch what our clients sell. If we don't tell them, they may never know."
        actions={
          <Button variant="primary" onClick={() => setOpen({ add: true })}>
            <Plus className="size-4" aria-hidden /> Add something
          </Button>
        }
        tabs={[
          { id: "new", label: "To check", count: n?.new, render: () => <ItemList show="new" onOpen={setOpen} /> },
          { id: "checked", label: "Checked", render: () => <ItemList show="checked" onOpen={setOpen} /> },
          { id: "dropped", label: "Left out", render: () => <ItemList show="dropped" onOpen={setOpen} /> },
          { id: "where", label: "Where we look", render: () => <Where /> },
        ]}
      />
      <ItemSheet open={open} kinds={list.data?.kinds_of_work ?? []} onClose={() => setOpen(null)} />
    </>
  );
}
