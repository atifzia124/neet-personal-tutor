import { redirect } from "next/navigation";

/** Analytics merged into Progress → Trends. */
export default function AnalyticsRedirect() {
  redirect("/progress?tab=trends");
}
