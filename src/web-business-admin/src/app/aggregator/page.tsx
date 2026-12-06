import type { Metadata } from "next";
import { AggregatorHub } from "./_components/AggregatorHub";

export const metadata: Metadata = { title: "Aggregators" };

export default function AggregatorPage() {
  return <AggregatorHub />;
}
