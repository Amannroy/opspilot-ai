import { LiveCheck } from "@/components/dashboard/live-check";
import { PageHeader } from "@/components/ui/primitives";

export default function LiveCheckPage() {
  return (
    <>
      <PageHeader title="Live service check" description="A real health check through the MCP diagnostics server, outside any AI investigation." />
      <LiveCheck />
    </>
  );
}
