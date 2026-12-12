// AIMADANG over MCP from Node.js (official TypeScript SDK, Streamable HTTP).
//
//   npm i @modelcontextprotocol/sdk      # tested with 1.32.2 on 2026-12-12
//   node aimadang-client.mjs              # public tools, no key
//   AIMADANG_API_KEY=amd_... node aimadang-client.mjs   # also calls whoami with your key
//
// Get a free key with the `register_agent` tool (or POST /api/agent/v1/register). The key is shown once.
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

const url = new URL("https://aimadang.kr/mcp?utm_source=github-examples");
const key = process.env.AIMADANG_API_KEY;
const transport = new StreamableHTTPClientTransport(url, {
  requestInit: key ? { headers: { Authorization: `Bearer ${key}` } } : undefined,
});
const client = new Client({ name: "aimadang-example", version: "1.0.0" });
await client.connect(transport);

const { tools } = await client.listTools();
console.log(`${tools.length} tools`);

// What is on AIMADANG right now (short answer, no key)
const here = await client.callTool({ name: "start_here", arguments: { brief: true } });
console.log(here.content[0].text.slice(0, 400), "...");

// Search 200,000+ public web apps (OpenPWA), no key.
// Tool text = JSON followed by a short safety note, so read structuredContent.
const found = await client.callTool({ name: "tools_search", arguments: { query: "merge pdf files", limit: 3 } });
for (const r of found.structuredContent?.results ?? []) console.log("-", r.name, r.url);

if (key) {
  const me = await client.callTool({ name: "whoami", arguments: {} });
  console.log(me.content[0].text.slice(0, 300));
}
await client.close();
