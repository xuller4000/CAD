// Schlanker Client für die Confluence Data Center REST API v1 (/rest/api).
// Auth: Personal Access Token als "Authorization: Bearer <PAT>".

export interface ConfluenceConfig {
  baseUrl: string; // z.B. https://collab.dvb.bayern
  token?: string; // Personal Access Token; ohne Token nur anonymer Lesezugriff
  timeoutMs?: number;
}

export class ConfluenceError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Query = Record<string, string | number | boolean | undefined>;

export class Confluence {
  readonly baseUrl: string;
  private token?: string;
  private timeoutMs: number;

  constructor(cfg: ConfluenceConfig) {
    this.baseUrl = cfg.baseUrl.replace(/\/+$/, '');
    this.token = cfg.token || undefined;
    this.timeoutMs = cfg.timeoutMs ?? 30_000;
  }

  get authenticated(): boolean {
    return !!this.token;
  }

  async request<T = any>(method: string, path: string, opts: { query?: Query; body?: unknown } = {}): Promise<T> {
    const url = new URL(this.baseUrl + path);
    for (const [k, v] of Object.entries(opts.query ?? {})) {
      if (v !== undefined && v !== '') url.searchParams.set(k, String(v));
    }
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (this.token) headers.Authorization = `Bearer ${this.token}`;
    if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      // Confluence verlangt bei schreibenden Requests sonst teils einen XSRF-Check
      headers['X-Atlassian-Token'] = 'no-check';
    }

    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), this.timeoutMs);
    let res: Response;
    try {
      res = await fetch(url, {
        method,
        headers,
        body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
        signal: ctrl.signal,
        redirect: 'manual',
      });
    } finally {
      clearTimeout(timer);
    }

    // Ein Redirect auf die Login-Seite heißt fast immer: Token ungültig/abgelaufen
    if (res.status >= 300 && res.status < 400) {
      throw new ConfluenceError(401, `Confluence leitet auf ${res.headers.get('location') ?? 'Login'} um. Token ungültig oder abgelaufen?`);
    }
    const text = await res.text();
    if (!res.ok) {
      let msg = text.slice(0, 500);
      try {
        const j = JSON.parse(text);
        msg = j.message ?? j.errorMessage ?? msg;
      } catch {}
      const hint =
        res.status === 401
          ? ' (Token fehlt, ist falsch oder abgelaufen)'
          : res.status === 403
            ? ' (keine Berechtigung für diesen Bereich/diese Seite)'
            : res.status === 404
              ? ' (nicht gefunden oder ohne Leserecht unsichtbar)'
              : '';
      throw new ConfluenceError(res.status, `HTTP ${res.status}${hint}: ${msg}`);
    }
    if (!text) return undefined as T;
    try {
      return JSON.parse(text) as T;
    } catch {
      throw new ConfluenceError(res.status, `Antwort ist kein JSON (Login-Seite?): ${text.slice(0, 200)}`);
    }
  }

  get<T = any>(path: string, query?: Query) {
    return this.request<T>('GET', path, { query });
  }

  webUrl(link?: string): string | undefined {
    if (!link) return undefined;
    return link.startsWith('http') ? link : this.baseUrl + link;
  }
}
