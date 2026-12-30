import type { NextConfig } from "next";

// Cache Components is left off on purpose: it keeps visited pages mounted in the background,
// which is risky when pages hold one organization's private data.
const nextConfig: NextConfig = {
  poweredByHeader: false,
  // The content policy is different for every page, so proxy.ts sets that one.
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "x-content-type-options", value: "nosniff" },
        { key: "x-frame-options", value: "DENY" },
        { key: "referrer-policy", value: "same-origin" },
        { key: "cross-origin-opener-policy", value: "same-origin" },
        { key: "permissions-policy", value: "camera=(), geolocation=(), microphone=()" },
        // Browsers ignore it on plain http, so it has no effect on localhost.
        { key: "strict-transport-security", value: "max-age=31536000; includeSubDomains" },
      ],
    },
  ],
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
};

export default nextConfig;
