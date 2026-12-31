import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { cookies, headers } from "next/headers";
import { THEME_COOKIE, themeFrom } from "@/lib/theme";
import { Toaster } from "@/components/toaster";
import { Providers } from "./providers";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "KnowledgeOS",
  description: "Ask questions about your organization's documents and check every answer.",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Reading it also makes every page render per request, which a fresh nonce needs.
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  const theme = themeFrom((await cookies()).get(THEME_COOKIE)?.value);
  return (
    <html lang="en" className={`${theme} ${geistSans.variable} ${geistMono.variable} antialiased`}>
      <body>
        <Providers nonce={nonce}>
          {children}
          <Toaster />
        </Providers>
      </body>
    </html>
  );
}
