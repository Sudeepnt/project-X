/** Everything the business keeps here, in one file to take away. */
import { Download } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Section } from "@/components/kit";
import { Button } from "@/components/ui";
import { ApiError, errorMessage } from "@/lib/api";
import { bpath, useMe } from "@/lib/queries";

export function ExportTab({ bid }: { bid: string }) {
  const owner = useMe().data?.businesses.find((b) => b.id === bid)?.role === "owner";
  const [busy, setBusy] = useState(false);
  const [got, setGot] = useState<string | null>(null);
  const take = async () => {
    setBusy(true);
    try {
      const res = await fetch(bpath(bid, "/export"), { credentials: "same-origin" });
      if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))) as Record<string, unknown>);
      const name = res.headers.get("content-disposition")?.match(/filename="?([^";]+)/)?.[1] ?? "your-data.zip";
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
      setGot(name);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Section title="Take all your data with you" subtitle="It is yours. Take a copy whenever you like, for any reason.">
      <ul className="mb-5 list-disc space-y-1.5 ps-5 text-sm text-foreground/80">
        <li>Your customers, deals, invoices, payments, books, contracts, jobs, team, content and settings.</li>
        <li>Every decision and the whole permanent record, in order.</li>
        <li>One file (a zip). Inside is a list of what is in it, what is left out and why, and how to read it.</li>
        <li>Passwords and keys for connected tools are not in it.</li>
      </ul>
      {owner ? (
        <Button variant="primary" loading={busy} icon={<Download className="size-4" />} onClick={take}>
          Download everything
        </Button>
      ) : (
        <p className="text-sm text-foreground/80">Only an owner can take a copy of everything.</p>
      )}
      <p aria-live="polite" className="mt-3 text-sm text-success">
        {got ? `Saved as ${got}. Keep it somewhere safe: it holds people's details.` : ""}
      </p>
    </Section>
  );
}
