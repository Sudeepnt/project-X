/** Our own company, for staff: the month's numbers, how far the plan has come, and the questions still open. */
import { HubPage } from "@/components/kit";
import { NumbersTab } from "./numbers";
import { QuestionsTab } from "./questions";
import { StagesTab } from "./stages";

export function Page() {
  return (
    <HubPage
      title="How we are doing"
      subtitle="Our own company, read from its records. Nothing here is typed in, except the two facts only a person can know."
      tabs={[
        { id: "numbers", label: "Numbers", render: () => <NumbersTab /> },
        { id: "plan", label: "How far we are", render: () => <StagesTab /> },
        { id: "questions", label: "What we don't know yet", render: () => <QuestionsTab /> },
      ]}
    />
  );
}
