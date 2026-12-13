import type { Metadata, Viewport } from "next";
import { Plus_Jakarta_Sans } from "next/font/google";
import "rag-ui-cpw/styles.css";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-jakarta",
});

export const metadata: Metadata = {
  title: "Insurellm Knowledge Assistant",
  description:
    "Ask about Insurellm's eight insurance platforms, client contracts and team. Every answer cites the company knowledge base.",
};

export const viewport: Viewport = {
  themeColor: "#0b1b33",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={jakarta.variable}>
      <body className="h-dvh overflow-hidden">{children}</body>
    </html>
  );
}
