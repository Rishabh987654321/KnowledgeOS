import { defineCloudflareConfig } from "@opennextjs/cloudflare";

// No incremental cache: pages show private data and nothing is cached on the server.
export default defineCloudflareConfig({});
