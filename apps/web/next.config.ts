import type { NextConfig } from "next";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const projectRoot = dirname(fileURLToPath(import.meta.url));

const nextConfig: NextConfig = {
  output: "standalone",
  // Callback query strings can carry one-time credentials. Never log them.
  logging: {incomingRequests: {ignore: [/^\/auth\//]}},
  allowedDevOrigins: ["localhost", "127.0.0.1"],
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  reactStrictMode: true,
  turbopack: {
    root: projectRoot,
  },
};

export default nextConfig;
