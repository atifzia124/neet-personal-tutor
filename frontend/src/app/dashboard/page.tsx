import { redirect } from "next/navigation";

/** Dashboard renamed to Today, matching the sidebar label. */
export default function DashboardRedirect() {
  redirect("/today");
}
