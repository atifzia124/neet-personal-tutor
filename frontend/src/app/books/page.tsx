import { redirect } from "next/navigation";

/** Books renamed to Read, matching the sidebar label. */
export default function BooksRedirect() {
  redirect("/read");
}
