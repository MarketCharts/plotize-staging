import type {MetadataRoute} from "next";
import {publicIndexingEnabled, publicOrigin} from "@/lib/marketing";
export const dynamic = "force-dynamic";

export default function robots(): MetadataRoute.Robots {
  if (!publicIndexingEnabled()) return {rules: {userAgent: "*", disallow: "/"}};
  return {
    rules: {userAgent: "*", allow: "/", disallow: [
      "/dashboard", "/projects", "/account", "/import", "/auth", "/api",
      "/signup", "/login", "/forgot-password", "/reset-password",
      "/privacy", "/terms", "/legal",
    ]},
    sitemap: new URL("/sitemap.xml", publicOrigin()).href,
  };
}
