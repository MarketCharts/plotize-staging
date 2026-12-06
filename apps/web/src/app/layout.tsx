import type { Metadata } from "next";
import type { ReactNode } from "react";
import {headers} from "next/headers";
import {hostedMode} from "@/lib/auth/config";
import {ApplicationNav} from "@/components/ApplicationNav";
import {PendingTextNavigation} from "@/components/PendingTextNavigation";
import {publicOrigin} from "@/lib/marketing";

import "./styles.css";
import "./commercial.css";

export const metadata: Metadata = {
  title: "Plotize",
  metadataBase: publicOrigin(),
  robots: {index: false, follow: false},
  applicationName: "Plotize",
  description: "Turn your data into clear charts and animated stories.",
  icons: { icon: "/icon.svg" },
  openGraph: {
    title: "Plotize",
    siteName: "Plotize",
    description: "Turn your data into clear charts and animated stories.",
    type: "website",
  },
  twitter: { card: "summary", title: "Plotize" },
};

export default async function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  await headers();
  const hosted = hostedMode();
  return (
    <html lang="en" data-runtime={hosted ? "hosted" : "local"}>
      <body>
        <PendingTextNavigation />
        <a className="skip-link" href="#main-content">Skip to content</a>
        <ApplicationNav authEnabled={hosted} />
        <main id="main-content" tabIndex={-1} className="app-main">{children}</main>
      </body>
    </html>
  );
}
