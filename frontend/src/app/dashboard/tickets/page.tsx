import { TicketList } from "@/components/dashboard/investigation-list";
import { PageHeader } from "@/components/ui/primitives";

export default function TicketsPage() {
  return (
    <>
      <PageHeader
        title="Incident tickets"
        description="Created only when you approve a report. A ticket is a record; OpsPilot never executes remediation."
      />
      <TicketList />
    </>
  );
}
