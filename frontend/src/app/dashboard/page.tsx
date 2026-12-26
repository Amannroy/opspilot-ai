import { InvestigationForm } from "@/components/dashboard/investigation-form";
import { PageHeader } from "@/components/ui/primitives";

export default function NewInvestigationPage() {
  return (
    <>
      <PageHeader
        title="New investigation"
        description="Pick a fictional ShopKart incident or describe your own. Four AI agents gather evidence and draft a report for you to review."
      />
      <InvestigationForm />
    </>
  );
}
