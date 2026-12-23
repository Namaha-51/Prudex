import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Prudex: check your startup idea before you build it",
  description:
    "Startup idea validation for India. Get simulated buyer feedback, competitor analysis, risks and next steps on one board.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
