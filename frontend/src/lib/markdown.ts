import MarkdownIt from 'markdown-it'

// The Assistant's answers come from a model, which reads text written by banks: treat them as
// untrusted. Raw HTML is off (markdown-it escapes it), and so are links and images, so an answer
// can format its figures (paragraphs, bold, lists, tables) but never point anywhere or load anything.
const markdown = new MarkdownIt({ html: false, linkify: false, typographer: false, breaks: true }).disable([
  'link',
  'image',
  'autolink',
])

// A table scrolls inside its own box on a phone, so the table itself can fill the width.
markdown.renderer.rules.table_open = () => '<div class="answer-table"><table>\n'
markdown.renderer.rules.table_close = () => '</table></div>\n'

/** Safe HTML for an answer: only the formatting markdown itself produces. */
export function renderAnswer(text: string): string {
  return markdown.render(text)
}
