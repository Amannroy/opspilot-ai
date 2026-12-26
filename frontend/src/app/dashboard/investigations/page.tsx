import { Plus } from "lucide-react";
import { InvestigationHistory } from "@/components/dashboard/investigation-list";
import { LinkButton } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/primitives";

export default function HistoryPage() {
  return (
    <>
      <PageHeader
        title="Investigation history"
        description="Every investigation in this account or guest session, newest first."
        action={<LinkButton href="/dashboard" size="sm" icon={<Plus className="size-4" aria-hidden />}>New investigation</LinkButton>}
      />
      <InvestigationHistory />
    </>
  );
}
