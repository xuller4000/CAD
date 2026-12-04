import { NodeHtmlMarkdown } from 'node-html-markdown';
import { marked } from 'marked';

const nhm = new NodeHtmlMarkdown({ keepDataImages: false, useLinkReferenceDefinitions: false });

// Gerenderte Confluence-Ansicht (body.view) -> Markdown.
export function viewToMarkdown(html: string, baseUrl: string): string {
  const cleaned = html
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/<style[\s\S]*?<\/style>/gi, '')
    // relative Links und Bilder absolut machen
    .replace(/(href|src)="\/(?!\/)/g, `$1="${baseUrl}/`);
  return nhm
    .translate(cleaned)
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

const escapeXml = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

// Markdown -> Confluence Storage Format (XHTML). Codeblöcke werden zum Code-Makro.
export function markdownToStorage(md: string): string {
  const renderer = new marked.Renderer();
  renderer.code = ({ text, lang }) => {
    const language = lang ? `<ac:parameter ac:name="language">${escapeXml(lang)}</ac:parameter>` : '';
    const body = text.replace(/]]>/g, ']]]]><![CDATA[>');
    return `<ac:structured-macro ac:name="code">${language}<ac:plain-text-body><![CDATA[${body}]]></ac:plain-text-body></ac:structured-macro>\n`;
  };
  const html = marked.parse(md, { renderer, async: false, gfm: true, breaks: false }) as string;
  // Storage Format ist XML: leere Elemente schließen, HTML-Entities ersetzen, die XML nicht kennt
  return html
    .replace(/<(br|hr)>/g, '<$1 />')
    .replace(/<(img|input)([^>]*?)\s*\/?>/g, '<$1$2 />')
    .replace(/&nbsp;/g, '&#160;');
}

export function truncate(s: string, max: number): string {
  if (s.length <= max) return s;
  return s.slice(0, max) + `\n\n[... gekürzt, ${s.length - max} weitere Zeichen. Mit größerem max_chars oder offset erneut abrufen.]`;
}

export function stripHighlight(s?: string): string | undefined {
  return s
    ?.replace(/@@@hl@@@|@@@endhl@@@/g, '')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&');
}
