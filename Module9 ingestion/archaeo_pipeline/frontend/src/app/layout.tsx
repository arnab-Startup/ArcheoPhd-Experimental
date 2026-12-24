import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ArchaeoPipeline — Multimodal Ingestion & Visual Grounding",
  description: "7-stage category-aware archaeological image ingestion, grounding, and retrieval workbench",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
