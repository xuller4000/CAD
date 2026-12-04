# confluence-mcp-worker

MCP-Server für das Confluence Data Center unter https://collab.dvb.bayern. Authentifiziert wird mit einem Personal Access Token (PAT), den du unter *Profil → Einstellungen → Persönliche Zugriffstoken* anlegst (`/plugins/personalaccesstokens/usertokens.action`). Läuft als Cloudflare Worker (Remote-Connector) oder lokal über stdio.

## Tools

Lesend: `confluence_search` (Freitext oder CQL), `confluence_get_page` (Markdown oder Storage-XHTML, lange Seiten mit `offset`), `confluence_get_children`, `confluence_list_spaces`, `confluence_get_space`, `confluence_get_comments`, `confluence_get_attachments`, `confluence_whoami`.

Schreibend, nur mit `CONFLUENCE_ALLOW_WRITE=true`: `confluence_create_page`, `confluence_update_page`, `confluence_add_comment`. Inhalt geht als Markdown rein und wird in Storage-Format umgewandelt (Codeblöcke werden zum Code-Makro), alternativ direkt als Storage-XHTML.

## Deploy als Cloudflare Worker

```sh
npm install
npx wrangler login
npx wrangler secret put MCP_TOKEN          # Zugangsschutz, z.B. openssl rand -hex 32
npx wrangler secret put CONFLUENCE_TOKEN   # dein PAT aus Confluence
npm run deploy
```

In Claude Code oder anderen Clients, die Header können:

```sh
claude mcp add --transport http confluence https://confluence-mcp.<subdomain>.workers.dev/mcp \
  --header "Authorization: Bearer <MCP_TOKEN>"
```

Als Custom Connector in claude.ai (Einstellungen → Konnektoren → Benutzerdefinierten Konnektor hinzufügen) lassen sich keine Header setzen. Dort das Geheimnis in den Pfad schreiben:

```
https://confluence-mcp.<subdomain>.workers.dev/mcp/<MCP_TOKEN>
```

Die URL ist dann selbst das Passwort, also nicht weitergeben.

## Lokal (stdio)

```sh
npm install
CONFLUENCE_TOKEN=<PAT> npm run stdio
```

Claude Desktop, `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "confluence": {
      "command": "npx",
      "args": ["tsx", "/pfad/zu/confluence-mcp-worker/src/stdio.ts"],
      "env": { "CONFLUENCE_TOKEN": "<PAT>", "CONFLUENCE_ALLOW_WRITE": "false" }
    }
  }
}
```

## Test

`npm test` ruft die Lese-Tools direkt gegen Confluence auf. Ohne `CONFLUENCE_TOKEN` siehst du nur, was anonym lesbar ist; mit Token zeigt `whoami` deinen Benutzer.

## Hinweise

- Der PAT hat dieselben Rechte wie dein Account. Ablaufdatum beim Anlegen setzen und bei Verdacht in Confluence widerrufen.
- Ein abgelaufener Token äußert sich als 401 oder als Redirect auf die Login-Seite; der Server meldet das im Klartext.
- `CONFLUENCE_BASE_URL` in `wrangler.jsonc` ändern, falls ein anderes Confluence DC angesprochen werden soll.

## Skill

`skill/confluence/SKILL.md` erklärt Claude, wie es den Connector benutzt (Suche, CQL, lange Seiten, Quellen angeben) und dass er nur lesend ist. In claude.ai unter Einstellungen → Skills `skill/confluence.zip` hochladen.
