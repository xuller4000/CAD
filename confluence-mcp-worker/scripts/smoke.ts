// Ruft die Lese-Tools direkt gegen Confluence auf (ohne MCP-Transport).
// Ohne CONFLUENCE_TOKEN nur anonym sichtbare Inhalte.
import { Confluence } from '../src/confluence.js';
import { callTool } from '../src/tools.js';

const c = new Confluence({ baseUrl: process.env.CONFLUENCE_BASE_URL ?? 'https://collab.dvb.bayern', token: process.env.CONFLUENCE_TOKEN });
const s = { allowWrite: false };
const show = (label: string, v: unknown) => console.log(`\n=== ${label}\n` + JSON.stringify(v, null, 2).slice(0, 1500));

show('whoami', await callTool(c, s, 'confluence_whoami'));
show('spaces', await callTool(c, s, 'confluence_list_spaces', { limit: 3 }));
const hits: any = await callTool(c, s, 'confluence_search', { query: process.argv[2] ?? 'Moodle', limit: 3 });
show('search', hits);
const id = hits.results.find((r: any) => r.type === 'page')?.id;
if (id) {
  show('page', await callTool(c, s, 'confluence_get_page', { page_id: id, max_chars: 800 }));
  show('children', await callTool(c, s, 'confluence_get_children', { page_id: id, limit: 3 }));
  show('attachments', await callTool(c, s, 'confluence_get_attachments', { page_id: id, limit: 3 }));
}
