---
name: confluence
description: Recherche im Confluence der bayerischen Hochschulen (collab.dvb.bayern) über den Confluence-Connector. Verwenden, wenn der Nutzer Confluence, collab.dvb.bayern, eine Wiki-Seite, einen Bereich (Space) oder einen Link der Form collab.dvb.bayern/spaces/.../pages/<id>/... erwähnt oder fragt, was in der Doku, im Wiki oder auf einer Confluence-Seite steht. Nur lesend; Seiten anlegen oder ändern ist nicht möglich.
---

# Confluence (collab.dvb.bayern), nur lesend

Der Connector greift mit dem persönlichen Zugriffstoken des Nutzers auf Confluence zu. Er sieht genau das, was der Nutzer im Browser sieht, nicht mehr. Die Tool-Namen können im Client ein Präfix tragen, gemeint sind immer die `confluence_*`-Tools.

## Ablauf

1. **Seite ist schon bekannt.** Bei einem Link die ID aus `/pages/<id>/` nehmen und direkt `confluence_get_page` mit `page_id` aufrufen. Bei Kurzlinks (`/x/...`) oder nur Titel plus Bereich: `confluence_get_page` mit `space` und exaktem `title`, sonst suchen.
2. **Suchen.** `confluence_search` mit Freitext für den Einstieg. Läuft die Suche ins Leere oder wird sie zu breit, auf CQL umsteigen:
   - `space = "TUMdssnat" AND type = page AND title ~ "Moodle"`
   - `siteSearch ~ "Prüfungsordnung" AND lastmodified >= now("-90d") ORDER BY lastmodified DESC`
   - `ancestor = 123456 AND text ~ "Raumplan"` sucht nur unterhalb einer Seite.
   - Den Bereichsschlüssel liefert das Suchergebnis (`space_key`) oder `confluence_list_spaces` mit `filter`.
3. **Lesen.** `confluence_get_page` liefert standardmäßig Markdown. Steht im Ergebnis `total_chars` deutlich über der gelieferten Länge, mit `offset` weiterlesen, statt den Inhalt zu erraten. `format: "storage"` nur verwenden, wenn Makros oder die exakte Struktur interessieren.
4. **Umfeld.** `breadcrumb` zeigt, wo die Seite hängt. `confluence_get_children` für Unterseiten, `confluence_get_comments` für Diskussionen, `confluence_get_attachments` für Anhänge.

## Regeln

- Immer den Link (`url`) der Seiten angeben, auf die sich die Antwort stützt, dazu das Datum der letzten Änderung, wenn Aktualität eine Rolle spielt.
- Nur wiedergeben, was auf den gelesenen Seiten steht. Findet sich nichts, das sagen und die verwendete Suche nennen, statt aus allgemeinem Wissen aufzufüllen.
- Anhänge kann der Connector nicht herunterladen. Den `download_url` an den Nutzer weitergeben, er öffnet ihn im angemeldeten Browser.
- Für einen Überblick über viele Seiten zuerst die Suchtreffer sichten und nur die zwei bis fünf relevanten Seiten vollständig lesen.
- Bei 401 oder dem Hinweis auf eine Umleitung zur Login-Seite ist der Token abgelaufen oder widerrufen. Der Nutzer muss in Confluence unter `/plugins/personalaccesstokens/usertokens.action` einen neuen anlegen und im Cloudflare-Dashboard beim Worker `confluence-mcp` als Secret `CONFLUENCE_TOKEN` eintragen. 403 oder 404 heißt meist: keine Leserechte auf diesen Bereich.

## Schreiben

Schreibrechte sind bewusst abgeschaltet. Will der Nutzer eine Seite anlegen, ändern oder kommentieren, den fertigen Text im Chat entwerfen (Markdown, passend zur Struktur der bestehenden Seite) und dazusagen, dass er ihn selbst in Confluence einfügt. Nicht anbieten, die Schreibtools freizuschalten, es sei denn, der Nutzer fragt ausdrücklich danach.
