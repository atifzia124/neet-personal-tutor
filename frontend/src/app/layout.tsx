import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Aarambh — AI NEET Tutor",
  description: "Personalized AI tutor for NEET-UG preparation.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        {/*
          Inter, linked at runtime rather than bundled through `next/font`.

          The whole type scale is drawn for Inter's metrics — the tight tracking
          on headings and the tabular numerals wherever figures are compared
          both assume it. But `next/font` fetches at *build* time, which makes
          `next build` fail on any machine or CI runner without egress to
          Google. A stylesheet link degrades instead: no network, and the stack
          falls back to system-ui with everything still laid out correctly.
        */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap"
        />
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
