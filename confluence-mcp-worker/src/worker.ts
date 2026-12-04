import { WebStandardStreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js';
import { Confluence } from './confluence.js';
import { makeServer, VERSION } from './tools.js';

interface Env {
  MCP_TOKEN: string; // Secret: schützt den Worker selbst
  CONFLUENCE_TOKEN?: string; // Secret: Personal Access Token aus Confluence
  CONFLUENCE_BASE_URL: string;
  CONFLUENCE_ALLOW_WRITE?: string;
}

const MCP_PATH = '/mcp';

async function sha256(v: string): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(v)));
}

async function safeEqual(given: string, token: string): Promise<boolean> {
  const [a, b] = await Promise.all([sha256(given), sha256(token)]);
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i];
  return diff === 0;
}

// Zwei Wege: Header "Authorization: Bearer <MCP_TOKEN>" (Claude Code, Desktop)
// oder Geheimnis im Pfad /mcp/<MCP_TOKEN> (claude.ai Custom Connector, der keine Header kann).
async function authorized(req: Request, pathname: string, token: string): Promise<boolean> {
  const bearer = /^Bearer (.+)$/.exec(req.headers.get('authorization') ?? '')?.[1];
  if (bearer) return safeEqual(bearer, token);
  const inPath = pathname.startsWith(MCP_PATH + '/') ? decodeURIComponent(pathname.slice(MCP_PATH.length + 1)) : '';
  return inPath ? safeEqual(inPath, token) : false;
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const { pathname } = new URL(req.url);
    if (pathname === '/' || pathname === '/health') {
      return Response.json({ name: 'confluence-mcp', version: VERSION, endpoint: MCP_PATH });
    }
    if (pathname !== MCP_PATH && !pathname.startsWith(MCP_PATH + '/')) return new Response('Not Found', { status: 404 });

    if (!env.MCP_TOKEN) {
      return new Response('MCP_TOKEN secret is not set. Run: wrangler secret put MCP_TOKEN', { status: 500 });
    }
    if (!(await authorized(req, pathname, env.MCP_TOKEN))) {
      return new Response('Unauthorized', { status: 401, headers: { 'WWW-Authenticate': 'Bearer' } });
    }

    const confluence = new Confluence({ baseUrl: env.CONFLUENCE_BASE_URL, token: env.CONFLUENCE_TOKEN });
    const server = makeServer(confluence, { allowWrite: env.CONFLUENCE_ALLOW_WRITE === 'true' });
    const transport = new WebStandardStreamableHTTPServerTransport({
      sessionIdGenerator: undefined, // stateless
      enableJsonResponse: true,
    });
    await server.connect(transport);
    return transport.handleRequest(req);
  },
};
