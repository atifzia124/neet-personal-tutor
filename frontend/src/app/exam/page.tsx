import { redirect } from "next/navigation";

/** Exam renamed to Exams, matching the sidebar label. */
export default function ExamRedirect() {
  redirect("/exams");
}
