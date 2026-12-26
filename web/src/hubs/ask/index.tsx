/** The assistant: talk to it, see and correct what it knows, its mail, and when and how it reaches you. */
import { HubPage } from "@/components/kit";
import { useParams } from "@/lib/nav";
import { useBid } from "@/lib/queries";
import { KnowsTab } from "./knows";
import { MailTab } from "./mail";
import { MailPage } from "./mail-page";
import { ReachTab } from "./reach";
import { SettingsTab } from "./settings";
import { TalkTab } from "./talk";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  // The only record this area opens by its own address is one email.
  if (id) return <MailPage bid={bid} id={id} />;
  return (
    <HubPage
      title="Assistant"
      subtitle="Say what you need in your own words. It books, reminds, looks things up, and asks before anything goes out."
      tabs={[
        { id: "talk", label: "Conversation", render: () => <TalkTab bid={bid} /> },
        { id: "knows", label: "What it knows", render: () => <KnowsTab bid={bid} /> },
        { id: "mail", label: "Mail", render: () => <MailTab bid={bid} /> },
        { id: "reach", label: "How it reaches you", render: () => <ReachTab bid={bid} /> },
        { id: "settings", label: "Settings", render: () => <SettingsTab bid={bid} /> },
      ]}
    />
  );
}
