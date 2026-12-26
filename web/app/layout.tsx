import "@fontsource-variable/archivo";
import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Everyone Housed",
  description: "How many people a shared building can hold, and why.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
