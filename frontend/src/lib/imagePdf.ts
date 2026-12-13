/** A one-page PDF holding a single picture and nothing else (#176, docs/design/chart-sharing.md): no
 * fonts and no text, so nothing but the pixels can end up in the file. */

export interface PdfImage {
  /** The picture's RGB pixels, 8 bits per channel, row after row, zlib-compressed (FlateDecode). */
  data: Uint8Array
  /** Its size in pixels. */
  width: number
  height: number
  /** The page's size in points (1/72 inch); the picture fills it. */
  pageWidth: number
  pageHeight: number
  /** The document's title, in its properties. */
  title: string
}

const encoder = new TextEncoder()

/** A PDF text string any title fits in: UTF-16BE with its byte order mark, written in hex. */
function pdfText(value: string): string {
  let hex = 'FEFF'
  for (let i = 0; i < value.length; i++) hex += value.charCodeAt(i).toString(16).padStart(4, '0').toUpperCase()
  return `<${hex}>`
}

function number(value: number): string {
  return String(Math.round(value * 100) / 100)
}

export function imagePdf(image: PdfImage): Uint8Array {
  const { width, height, pageWidth, pageHeight } = image
  const content = `q ${number(pageWidth)} 0 0 ${number(pageHeight)} 0 0 cm /Im0 Do Q`
  const objects: (string | [string, Uint8Array, string])[] = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${number(pageWidth)} ${number(pageHeight)}] ` +
      '/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>',
    `<< /Length ${content.length} >>\nstream\n${content}\nendstream`,
    [
      `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /ColorSpace /DeviceRGB ` +
        `/BitsPerComponent 8 /Filter /FlateDecode /Length ${image.data.length} >>\nstream\n`,
      image.data,
      '\nendstream',
    ],
    `<< /Title ${pdfText(image.title)} /Creator (Croesus) /Producer (Croesus) >>`,
  ]

  const chunks: Uint8Array[] = []
  let length = 0
  const push = (chunk: string | Uint8Array) => {
    const bytes = typeof chunk === 'string' ? encoder.encode(chunk) : chunk
    chunks.push(bytes)
    length += bytes.length
  }

  // The binary comment line tells file transfer tools the file isn't plain text.
  push('%PDF-1.4\n')
  push(new Uint8Array([0x25, 0xe2, 0xe3, 0xcf, 0xd3, 0x0a]))
  const offsets: number[] = []
  objects.forEach((object, index) => {
    offsets.push(length)
    push(`${index + 1} 0 obj\n`)
    if (typeof object === 'string') push(object)
    else object.forEach(push)
    push('\nendobj\n')
  })
  const xref = length
  push(`xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`)
  for (const offset of offsets) push(`${String(offset).padStart(10, '0')} 00000 n \n`)
  push(`trailer\n<< /Size ${objects.length + 1} /Root 1 0 R /Info ${objects.length} 0 R >>\nstartxref\n${xref}\n%%EOF\n`)

  const file = new Uint8Array(length)
  let at = 0
  for (const chunk of chunks) {
    file.set(chunk, at)
    at += chunk.length
  }
  return file
}

/** The canvas's pixels as compressed RGB, its alpha dropped (the picture's background is opaque). */
export async function canvasRgb(canvas: HTMLCanvasElement): Promise<Uint8Array> {
  const context = canvas.getContext('2d')
  if (!context) throw new Error('No 2D context on the canvas')
  const { data } = context.getImageData(0, 0, canvas.width, canvas.height)
  const rgb = new Uint8Array((data.length / 4) * 3)
  for (let from = 0, to = 0; from < data.length; from += 4, to += 3) {
    rgb[to] = data[from]!
    rgb[to + 1] = data[from + 1]!
    rgb[to + 2] = data[from + 2]!
  }
  const stream = new ReadableStream<BufferSource>({
    start(controller) {
      controller.enqueue(rgb)
      controller.close()
    },
  }).pipeThrough(new CompressionStream('deflate'))
  return new Uint8Array(await new Response(stream).arrayBuffer())
}
