import type { ReactNode } from "react";
import { ManageFrame } from "@/components/shell/manage-nav";

/** Udhaar / Khata is listed inside Manage: the same inner navigation beside the screen. */
export default function Layout({ children }: { children: ReactNode }) {
  return <ManageFrame>{children}</ManageFrame>;
}
