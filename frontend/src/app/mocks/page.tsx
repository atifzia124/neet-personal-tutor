import { redirect } from "next/navigation";

/** Mock Tests merged into Exams (CBT Mode) — NEET-UG goes computer-based from 2027, so two timed-test screens taught the wrong interface half the time. */
export default function MocksRedirect() {
  redirect("/exams");
}
