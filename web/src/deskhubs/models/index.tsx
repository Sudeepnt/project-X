/** Our own small models, for staff: what can be taught, the examples, and the models made from them. */
import { HubPage } from "@/components/kit";
import { Card } from "@/components/ui";
import { ModelsTab } from "./models";
import { TeachTab } from "./teach";

export function Page() {
  return (
    <HubPage
      title="Our own AI"
      subtitle="Small AI models of our own do one kind of work each, cheaper than the big ones we rent, and learn only from work businesses approved and agreed to share."
      tabs={[
        { id: "models", label: "Models", render: () => <ModelsTab /> },
        { id: "teach", label: "What we can teach", render: () => <TeachTab /> },
      ]}
    >
      <Card className="mb-5 px-5 py-4 text-sm text-foreground/80">
        Putting a model to work means it answers that kind of work first, for every business that uses our AI. Each
        answer is still checked, and one that fails goes to a bigger model as before.
      </Card>
    </HubPage>
  );
}
