import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Prudex — Decision Maps",
  description: "A clear decision map for people building a product.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
