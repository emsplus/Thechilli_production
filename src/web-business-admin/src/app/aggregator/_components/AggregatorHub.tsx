"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Store } from "lucide-react";
import { Card, EmptyState } from "@/components/ui";
import { PageHeader, PillTabs } from "@chilli/ui";
import { useCan } from "@/lib/useRole";
import { StoreMappingsSection } from "./StoreMappingsSection";
import { MenuMappingSection } from "./MenuMappingSection";
import { OrdersQueueSection } from "./OrdersQueueSection";
import { SettlementsSection } from "./SettlementsSection";

type TabId = "stores" | "menu" | "orders" | "settlements";
const TABS: { value: TabId; label: string }[] = [
  { value: "stores", label: "Store mappings" },
  { value: "menu", label: "Menu mapping" },
  { value: "orders", label: "Orders" },
  { value: "settlements", label: "Settlements" },
];

/**
 * Manage > Operations > Aggregators (own URL /aggregator, drawn inside the Manage frame): Swiggy / Zomato style
 * marketplace integration against aggregator-service (app/api/routes.py). Four pill tabs: link each outlet to its
 * provider store id, map internal menu items to the provider's SKUs, work the incoming orders queue, and (lightly)
 * import / reconcile provider settlements.
 */
export function AggregatorHub() {
  const router = useRouter();
  const params = useSearchParams();
  const { can, has, ready } = useCan();
  const offered = has("aggregator"); // business capability: docs/BUSINESS_TYPES.md
  const allowed = ready && offered && can("delivery.manage");

  const raw = params.get("tab") as TabId | null;
  const tab: TabId = raw && TABS.some((t) => t.value === raw) ? raw : "stores";
  const setTab = (v: string) => router.replace(`/aggregator?tab=${v}`, { scroll: false });

  const header = <PageHeader title="Aggregators" description="Swiggy, Zomato and other marketplace orders: link your outlets and menu, then work the orders queue." />;
  if (ready && !offered) return <>{header}<Card><EmptyState icon={<Store />} title="Aggregators are not part of your plan" hint="Ask Chilli support to turn on the aggregator module for this restaurant." /></Card></>;
  if (ready && !allowed) return <>{header}<Card><EmptyState icon={<Store />} title="Not available for your role" hint="Ask the owner to give your role the delivery / aggregator permission." /></Card></>;
  if (!ready) return <>{header}</>;

  return (
    <>
      {header}
      <div className="mb-4 max-w-full overflow-x-auto">
        <PillTabs label="Aggregator sections" value={tab} onValueChange={setTab} items={TABS.map((t) => ({ value: t.value, label: t.label, content: null }))} />
      </div>
      {tab === "stores" && <StoreMappingsSection />}
      {tab === "menu" && <MenuMappingSection />}
      {tab === "orders" && <OrdersQueueSection />}
      {tab === "settlements" && <SettlementsSection />}
    </>
  );
}
