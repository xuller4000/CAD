import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { CallToolRequestSchema, ListToolsRequestSchema, type Tool } from '@modelcontextprotocol/sdk/types.js';
import { Confluence } from './confluence.js';
import { markdownToStorage, stripHighlight, truncate, viewToMarkdown } from './convert.js';

export const VERSION = '0.1.0';

export interface Settings {
  allowWrite: boolean;
}

const READ = { readOnlyHint: true, openWorldHint: true } as const;
const WRITE = { readOnlyHint: false, destructiveHint: false, openWorldHint: true } as const;

const READ_TOOLS: Tool[] = [
  {
    name: 'confluence_search',
    description:
      'Durchsucht Confluence. Freitext wird als siteSearch ausgeführt; alternativ eine CQL-Abfrage übergeben ' +
      '(z.B. \'space = "ABC" AND type = page AND title ~ "Protokoll" ORDER BY lastmodified DESC\'). ' +
      'Liefert Seiten-IDs, Titel, Bereich, Auszug und Link.',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: 'Suchbegriff(e) oder CQL' },
        space: { type: 'string', description: 'Optional: auf einen Bereichsschlüssel einschränken (nur bei Freitext)' },
        type: { type: 'string', enum: ['page', 'blogpost', 'attachment', 'comment'], description: 'Optional: Inhaltstyp (nur bei Freitext)' },
        limit: { type: 'number', description: 'Max. Treffer (Standard 10, max 50)' },
        start: { type: 'number', description: 'Offset für Paging' },
      },
      required: ['query'],
    },
    annotations: { title: 'Confluence durchsuchen', ...READ },
  },
  {
    name: 'confluence_get_page',
    description:
      'Liest eine Seite oder einen Blogpost. Entweder page_id oder space + title angeben. ' +
      'format "markdown" (Standard) liefert lesbaren Text aus der gerenderten Ansicht, "storage" das rohe XHTML zum Bearbeiten.',
    inputSchema: {
      type: 'object',
      properties: {
        page_id: { type: 'string', description: 'Seiten-ID (aus Suche oder URL /pages/<id>/...)' },
        space: { type: 'string', description: 'Bereichsschlüssel, zusammen mit title' },
        title: { type: 'string', description: 'Exakter Seitentitel, zusammen mit space' },
        format: { type: 'string', enum: ['markdown', 'storage'], description: 'Standard: markdown' },
        max_chars: { type: 'number', description: 'Max. Zeichen des Inhalts (Standard 40000)' },
        offset: { type: 'number', description: 'Ab diesem Zeichen lesen (für lange Seiten)' },
      },
    },
    annotations: { title: 'Seite lesen', ...READ },
  },
  {
    name: 'confluence_get_children',
    description: 'Listet die direkten Unterseiten einer Seite (für Navigation im Seitenbaum).',
    inputSchema: {
      type: 'object',
      properties: {
        page_id: { type: 'string' },
        limit: { type: 'number', description: 'Standard 50, max 200' },
        start: { type: 'number' },
      },
      required: ['page_id'],
    },
    annotations: { title: 'Unterseiten', ...READ },
  },
  {
    name: 'confluence_list_spaces',
    description: 'Listet Bereiche (Spaces), auf die der Token Zugriff hat. Optional nach Name/Schlüssel filtern.',
    inputSchema: {
      type: 'object',
      properties: {
        filter: { type: 'string', description: 'Optional: Teilstring in Name oder Schlüssel' },
        type: { type: 'string', enum: ['global', 'personal'] },
        favourite: { type: 'boolean', description: 'Nur als Favorit markierte Bereiche' },
        limit: { type: 'number', description: 'Standard 50, max 200' },
        start: { type: 'number' },
      },
    },
    annotations: { title: 'Bereiche auflisten', ...READ },
  },
  {
    name: 'confluence_get_space',
    description: 'Details zu einem Bereich inkl. Beschreibung und Startseite.',
    inputSchema: {
      type: 'object',
      properties: { space: { type: 'string', description: 'Bereichsschlüssel' } },
      required: ['space'],
    },
    annotations: { title: 'Bereich', ...READ },
  },
  {
    name: 'confluence_get_comments',
    description: 'Liest die Kommentare einer Seite als Markdown.',
    inputSchema: {
      type: 'object',
      properties: { page_id: { type: 'string' }, limit: { type: 'number', description: 'Standard 50' } },
      required: ['page_id'],
    },
    annotations: { title: 'Kommentare', ...READ },
  },
  {
    name: 'confluence_get_attachments',
    description: 'Listet die Anhänge einer Seite mit Dateiname, Typ, Größe und Download-Link.',
    inputSchema: {
      type: 'object',
      properties: { page_id: { type: 'string' }, limit: { type: 'number', description: 'Standard 50' } },
      required: ['page_id'],
    },
    annotations: { title: 'Anhänge', ...READ },
  },
  {
    name: 'confluence_whoami',
    description: 'Zeigt, als welcher Benutzer der Server angemeldet ist (prüft den Token).',
    inputSchema: { type: 'object', properties: {} },
    annotations: { title: 'Angemeldeter Benutzer', ...READ },
  },
];

const BODY_PROPS = {
  body: { type: 'string', description: 'Inhalt' },
  body_format: { type: 'string', enum: ['markdown', 'storage'], description: 'markdown (Standard) oder Confluence-Storage-XHTML' },
} as const;

const WRITE_TOOLS: Tool[] = [
  {
    name: 'confluence_create_page',
    description: 'Legt eine neue Seite an, optional unterhalb einer Elternseite.',
    inputSchema: {
      type: 'object',
      properties: {
        space: { type: 'string', description: 'Bereichsschlüssel' },
        title: { type: 'string' },
        parent_id: { type: 'string', description: 'Optional: ID der Elternseite' },
        ...BODY_PROPS,
      },
      required: ['space', 'title', 'body'],
    },
    annotations: { title: 'Seite anlegen', ...WRITE },
  },
  {
    name: 'confluence_update_page',
    description:
      'Überschreibt Inhalt und/oder Titel einer bestehenden Seite (neue Version). Die Versionsnummer wird automatisch erhöht. ' +
      'Wer nur einen Teil ändern will: erst mit confluence_get_page format=storage lesen, ändern, dann komplett zurückschreiben.',
    inputSchema: {
      type: 'object',
      properties: {
        page_id: { type: 'string' },
        title: { type: 'string', description: 'Optional: neuer Titel' },
        ...BODY_PROPS,
        append: { type: 'boolean', description: 'true: body an den bestehenden Inhalt anhängen statt ersetzen' },
        version_comment: { type: 'string', description: 'Optional: Änderungskommentar' },
      },
      required: ['page_id'],
    },
    annotations: { title: 'Seite ändern', ...WRITE, destructiveHint: true },
  },
  {
    name: 'confluence_add_comment',
    description: 'Fügt einer Seite einen Kommentar hinzu (optional als Antwort auf einen Kommentar).',
    inputSchema: {
      type: 'object',
      properties: {
        page_id: { type: 'string' },
        parent_comment_id: { type: 'string', description: 'Optional: Antwort auf diesen Kommentar' },
        ...BODY_PROPS,
      },
      required: ['page_id', 'body'],
    },
    annotations: { title: 'Kommentar schreiben', ...WRITE },
  },
];

export function toolList(s: Settings): Tool[] {
  return s.allowWrite ? [...READ_TOOLS, ...WRITE_TOOLS] : READ_TOOLS;
}

// ---------- Helfer ----------

const clamp = (v: unknown, def: number, max: number) => {
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? Math.min(Math.floor(n), max) : def;
};
const str = (v: unknown) => (typeof v === 'string' && v.trim() ? v.trim() : undefined);
const need = (v: unknown, name: string) => {
  const s = str(v);
  if (!s) throw new Error(`Parameter "${name}" fehlt`);
  return s;
};
const cqlQuote = (s: string) => `"${s.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
const looksLikeCql = (q: string) =>
  /\b(space|type|title|text|label|creator|contributor|ancestor|parent|id|lastmodified|created|siteSearch)\s*(=|!=|~|!~|>|<|\bin\b)/i.test(q);

const toStorage = (body: string, format?: unknown) => (format === 'storage' ? body : markdownToStorage(body));

function summarizeContent(c: Confluence, x: any) {
  return {
    id: x.id,
    type: x.type,
    title: x.title,
    space: x.space?.key,
    version: x.version?.number,
    last_modified: x.version?.when,
    last_modified_by: x.version?.by?.displayName,
    url: c.webUrl(x._links?.webui),
  };
}

// ---------- Ausführung ----------

export async function callTool(c: Confluence, s: Settings, name: string, a: Record<string, any> = {}): Promise<unknown> {
  if (WRITE_TOOLS.some((t) => t.name === name) && !s.allowWrite) {
    throw new Error('Schreibzugriff ist deaktiviert (CONFLUENCE_ALLOW_WRITE=true setzen).');
  }

  switch (name) {
    case 'confluence_search': {
      const q = need(a.query, 'query');
      let cql: string;
      if (looksLikeCql(q)) {
        cql = q;
      } else {
        const parts = [`siteSearch ~ ${cqlQuote(q)}`];
        if (str(a.space)) parts.push(`space = ${cqlQuote(a.space)}`);
        if (str(a.type)) parts.push(`type = ${cqlQuote(a.type)}`);
        cql = parts.join(' AND ');
      }
      const r = await c.get('/rest/api/search', {
        cql,
        limit: clamp(a.limit, 10, 50),
        start: clamp(a.start, 0, 10_000),
        excerpt: 'highlight',
      });
      return {
        cql,
        total: r.totalSize,
        start: r.start,
        results: (r.results ?? []).map((x: any) => ({
          id: x.content?.id,
          type: x.content?.type ?? x.entityType,
          title: stripHighlight(x.title),
          space: x.resultGlobalContainer?.title,
          space_key: /\/spaces\/([^/]+)/.exec(x.resultGlobalContainer?.displayUrl ?? '')?.[1],
          excerpt: stripHighlight(x.excerpt),
          last_modified: x.lastModified,
          url: c.webUrl(x.url),
        })),
      };
    }

    case 'confluence_get_page': {
      const format = a.format === 'storage' ? 'storage' : 'markdown';
      const expand = `space,version,ancestors,body.${format === 'storage' ? 'storage' : 'view'}`;
      let page: any;
      if (str(a.page_id)) {
        page = await c.get(`/rest/api/content/${encodeURIComponent(a.page_id)}`, { expand });
      } else if (str(a.space) && str(a.title)) {
        const r = await c.get('/rest/api/content', { spaceKey: a.space, title: a.title, expand, limit: 1 });
        page = r.results?.[0];
        if (!page) throw new Error(`Keine Seite "${a.title}" im Bereich ${a.space} gefunden`);
      } else {
        throw new Error('page_id oder space + title angeben');
      }
      const raw = format === 'storage' ? page.body?.storage?.value ?? '' : viewToMarkdown(page.body?.view?.value ?? '', c.baseUrl);
      const offset = clamp(a.offset, 0, Number.MAX_SAFE_INTEGER);
      const content = truncate(raw.slice(offset), clamp(a.max_chars, 40_000, 500_000));
      return {
        ...summarizeContent(c, page),
        breadcrumb: (page.ancestors ?? []).map((p: any) => ({ id: p.id, title: p.title })),
        format,
        total_chars: raw.length,
        offset,
        content,
      };
    }

    case 'confluence_get_children': {
      const id = need(a.page_id, 'page_id');
      const r = await c.get(`/rest/api/content/${encodeURIComponent(id)}/child/page`, {
        limit: clamp(a.limit, 50, 200),
        start: clamp(a.start, 0, 100_000),
        expand: 'version',
      });
      return {
        size: r.size,
        has_more: !!r._links?.next,
        children: (r.results ?? []).map((x: any) => summarizeContent(c, x)),
      };
    }

    case 'confluence_list_spaces': {
      const filter = str(a.filter)?.toLowerCase();
      const limit = clamp(a.limit, 50, 200);
      const query = {
        type: str(a.type),
        favourite: a.favourite === true ? true : undefined,
        status: 'current',
      };
      const out: any[] = [];
      let start = clamp(a.start, 0, 100_000);
      // Mit Filter mehrere Seiten durchgehen, da die API keinen Namensfilter kennt
      for (let page = 0; page < (filter ? 20 : 1) && out.length < limit; page++) {
        const r = await c.get('/rest/api/space', { ...query, limit: filter ? 200 : limit, start });
        const items = r.results ?? [];
        for (const x of items) {
          if (filter && !`${x.key} ${x.name}`.toLowerCase().includes(filter)) continue;
          out.push({ key: x.key, name: x.name, type: x.type, url: c.webUrl(x._links?.webui) });
          if (out.length >= limit) break;
        }
        if (!r._links?.next || items.length === 0) break;
        start += items.length;
      }
      return { count: out.length, spaces: out };
    }

    case 'confluence_get_space': {
      const key = need(a.space, 'space');
      const x = await c.get(`/rest/api/space/${encodeURIComponent(key)}`, { expand: 'description.plain,homepage' });
      return {
        key: x.key,
        name: x.name,
        type: x.type,
        description: x.description?.plain?.value,
        homepage: x.homepage ? { id: x.homepage.id, title: x.homepage.title } : undefined,
        url: c.webUrl(x._links?.webui),
      };
    }

    case 'confluence_get_comments': {
      const id = need(a.page_id, 'page_id');
      const r = await c.get(`/rest/api/content/${encodeURIComponent(id)}/child/comment`, {
        expand: 'body.view,version,ancestors',
        depth: 'all',
        limit: clamp(a.limit, 50, 200),
      });
      return {
        count: r.size,
        comments: (r.results ?? []).map((x: any) => ({
          id: x.id,
          author: x.version?.by?.displayName,
          created: x.version?.when,
          reply_to: x.ancestors?.length ? x.ancestors[x.ancestors.length - 1].id : undefined,
          text: viewToMarkdown(x.body?.view?.value ?? '', c.baseUrl),
        })),
      };
    }

    case 'confluence_get_attachments': {
      const id = need(a.page_id, 'page_id');
      const r = await c.get(`/rest/api/content/${encodeURIComponent(id)}/child/attachment`, {
        limit: clamp(a.limit, 50, 200),
        expand: 'version',
      });
      return {
        count: r.size,
        attachments: (r.results ?? []).map((x: any) => ({
          id: x.id,
          filename: x.title,
          media_type: x.extensions?.mediaType ?? x.metadata?.mediaType,
          size_bytes: x.extensions?.fileSize,
          comment: x.extensions?.comment,
          version: x.version?.number,
          download_url: c.webUrl(x._links?.download),
        })),
      };
    }

    case 'confluence_whoami': {
      if (!c.authenticated) return { authenticated: false, note: 'Kein CONFLUENCE_TOKEN gesetzt, nur anonymer Lesezugriff.' };
      const u = await c.get('/rest/api/user/current');
      return { authenticated: true, username: u.username, display_name: u.displayName, user_key: u.userKey };
    }

    case 'confluence_create_page': {
      const space = need(a.space, 'space');
      const title = need(a.title, 'title');
      const body = need(a.body, 'body');
      const x = await c.request('POST', '/rest/api/content', {
        query: { expand: 'space,version' },
        body: {
          type: 'page',
          title,
          space: { key: space },
          ancestors: str(a.parent_id) ? [{ id: a.parent_id }] : undefined,
          body: { storage: { value: toStorage(body, a.body_format), representation: 'storage' } },
        },
      });
      return { created: true, ...summarizeContent(c, x) };
    }

    case 'confluence_update_page': {
      const id = need(a.page_id, 'page_id');
      if (!str(a.body) && !str(a.title)) throw new Error('body und/oder title angeben');
      const cur = await c.get(`/rest/api/content/${encodeURIComponent(id)}`, { expand: 'body.storage,version,space' });
      let value: string = cur.body?.storage?.value ?? '';
      if (str(a.body)) {
        const add = toStorage(a.body, a.body_format);
        value = a.append === true ? value + add : add;
      }
      const x = await c.request('PUT', `/rest/api/content/${encodeURIComponent(id)}`, {
        query: { expand: 'space,version' },
        body: {
          id,
          type: cur.type,
          title: str(a.title) ?? cur.title,
          version: { number: cur.version.number + 1, message: str(a.version_comment), minorEdit: false },
          body: { storage: { value, representation: 'storage' } },
        },
      });
      return { updated: true, previous_version: cur.version.number, ...summarizeContent(c, x) };
    }

    case 'confluence_add_comment': {
      const id = need(a.page_id, 'page_id');
      const body = need(a.body, 'body');
      const x = await c.request('POST', '/rest/api/content', {
        body: {
          type: 'comment',
          container: { id, type: 'page' },
          ancestors: str(a.parent_comment_id) ? [{ id: a.parent_comment_id }] : undefined,
          body: { storage: { value: toStorage(body, a.body_format), representation: 'storage' } },
        },
      });
      return { created: true, id: x.id, url: c.webUrl(x._links?.webui) };
    }

    default:
      throw new Error(`Unbekanntes Tool: ${name}`);
  }
}

export function makeServer(c: Confluence, s: Settings): Server {
  const server = new Server(
    { name: 'confluence', version: VERSION },
    {
      capabilities: { tools: {} },
      instructions:
        `Zugriff auf das Confluence unter ${c.baseUrl}. Typischer Ablauf: confluence_search (Freitext oder CQL), ` +
        'dann confluence_get_page mit der ID. Seiten-IDs stehen auch in URLs (/pages/<id>/...). ' +
        (s.allowWrite ? 'Vor dem Anlegen oder Ändern von Seiten den Nutzer kurz bestätigen lassen.' : 'Der Server ist nur lesend.'),
    },
  );
  server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: toolList(s) }));
  server.setRequestHandler(CallToolRequestSchema, async (req) => {
    try {
      const result = await callTool(c, s, req.params.name, req.params.arguments ?? {});
      return { content: [{ type: 'text', text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      return { content: [{ type: 'text', text: `Fehler: ${e instanceof Error ? e.message : String(e)}` }], isError: true };
    }
  });
  return server;
}
