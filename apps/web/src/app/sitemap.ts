import type {MetadataRoute} from "next";
import {publicIndexingEnabled, publicOrigin, publicPages} from "@/lib/marketing";
export const dynamic = "force-dynamic";

export default function sitemap(): MetadataRoute.Sitemap {
  if (!publicIndexingEnabled()) return [];
  return publicPages.map(path => ({url: new URL(path, publicOrigin()).href}));
}
