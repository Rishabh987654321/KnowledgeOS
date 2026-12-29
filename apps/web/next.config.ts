import type { NextConfig } from "next";

// Cache Components is left off on purpose: it keeps visited pages mounted in the background,
// which is risky when pages hold one organization's private data.
const nextConfig: NextConfig = {
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
};

export default nextConfig;
