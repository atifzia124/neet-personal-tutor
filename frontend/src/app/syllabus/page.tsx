import { redirect } from "next/navigation";

/** Syllabus merged into Progress → Syllabus. */
export default function SyllabusRedirect() {
  redirect("/progress?tab=syllabus");
}
