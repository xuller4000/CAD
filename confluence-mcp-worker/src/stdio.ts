// Lokaler Betrieb über stdio, z.B. für Claude Desktop oder Claude Code:
//   CONFLUENCE_TOKEN=... npx tsx src/stdio.ts
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { Confluence } from './confluence.js';
import { makeServer } from './tools.js';

const confluence = new Confluence({
  baseUrl: process.env.CONFLUENCE_BASE_URL ?? 'https://collab.dvb.bayern',
  token: process.env.CONFLUENCE_TOKEN,
});
const server = makeServer(confluence, { allowWrite: process.env.CONFLUENCE_ALLOW_WRITE === 'true' });
await server.connect(new StdioServerTransport());
