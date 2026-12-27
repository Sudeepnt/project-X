import { HubPage } from "@/components/kit";
import { useMe } from "@/lib/queries";
import { Clients } from "./clients";
import { Platforms } from "./platforms";

export function Page() {
  const staff = useMe().data?.user?.is_staff;
  return (
    <HubPage
      title="Posts"
      subtitle="What goes out for the businesses you look after. You see times and counts, never their words."
      tabs={[
        { id: "clients", label: "Businesses", render: () => <Clients /> },
        ...(staff ? [{ id: "platforms", label: "Platforms", render: () => <Platforms /> }] : []),
      ]}
    />
  );
}
