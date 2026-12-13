// Sharing a single Dashboard widget or Insights chart as a picture (#176, docs/design/chart-sharing.md):
// the card as it is on screen, without its controls, with a caption under it, as PNG or PDF.

import { domToCanvas } from 'modern-screenshot'
import { canvasRgb, imagePdf } from './imagePdf'
import type { Scope } from '../stores/scope'

export type ShareFormat = 'png' | 'pdf'

/** Put on anything in a card that's a control rather than content: it's left out of the picture. */
export const SHARE_HIDE_ATTR = 'data-share-hide'

/** The picture's pixels per CSS pixel. */
export const SHARE_SCALE = 2
/** The margin around the card and the caption's height, in CSS pixels. */
const MARGIN = 24
const CAPTION = 36
/** A CSS pixel in PDF points (96 dpi to 72). */
const POINTS_PER_PX = 0.75

/** "trendChart" → "trend-chart", for a file name. */
export function shareSlug(name: string): string {
  return name
    .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
}

export function shareName(slug: string, view: Scope, inHousehold: boolean, date: string, format: ShareFormat): string {
  const household = inHousehold && view === 'household' ? '-household' : ''
  return `croesus-${slug}${household}-${date}.${format}`
}

export interface CaptionText {
  household: string
  mine: string
  hidden: string
}

/** The line under the card: the view in a household (it says whose money is in it), the day, and
 * whether amounts are hidden. */
export function shareCaption(text: CaptionText, view: Scope, inHousehold: boolean, day: string, hidden: boolean): string {
  const parts = inHousehold ? [view === 'household' ? text.household : text.mine, day] : [day]
  if (hidden) parts.push(text.hidden)
  return parts.join(' · ')
}

/** Whether a node goes into the picture: not a control, and not a field (whose value no format
 * helper writes, so hiding amounts couldn't reach it). */
export function shareIncludes(node: Node): boolean {
  if (!(node instanceof Element)) return true
  if (node.hasAttribute(SHARE_HIDE_ATTR)) return false
  return !['INPUT', 'TEXTAREA', 'SELECT'].includes(node.tagName)
}

export interface CaptionStyle {
  background: string
  color: string
  fontFamily: string
}

/** The card as a canvas, with the margin and the caption around it. */
export async function shareCanvas(card: HTMLElement, caption: string, style: CaptionStyle): Promise<HTMLCanvasElement> {
  const shot = await domToCanvas(card, { scale: SHARE_SCALE, filter: shareIncludes, backgroundColor: null })
  const width = card.offsetWidth + MARGIN * 2
  const height = card.offsetHeight + MARGIN + CAPTION
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(width * SHARE_SCALE)
  canvas.height = Math.round(height * SHARE_SCALE)
  const context = canvas.getContext('2d')
  if (!context) throw new Error('No 2D context on the canvas')
  context.scale(SHARE_SCALE, SHARE_SCALE)
  context.fillStyle = style.background
  context.fillRect(0, 0, width, height)
  context.drawImage(shot, MARGIN, MARGIN, card.offsetWidth, card.offsetHeight)

  const baseline = MARGIN + card.offsetHeight + CAPTION / 2 + 4
  context.fillStyle = style.color
  context.font = `500 12px ${style.fontFamily}`
  context.textAlign = 'left'
  context.fillText(caption, MARGIN, baseline)
  context.font = `800 12px ${style.fontFamily}`
  context.textAlign = 'right'
  context.fillText('Croesus', width - MARGIN, baseline)
  return canvas
}

/** The picture as a file of the chosen format. */
export async function shareFile(canvas: HTMLCanvasElement, format: ShareFormat, title: string): Promise<Blob> {
  if (format === 'pdf') {
    const pdf = imagePdf({
      data: await canvasRgb(canvas),
      width: canvas.width,
      height: canvas.height,
      pageWidth: (canvas.width / SHARE_SCALE) * POINTS_PER_PX,
      pageHeight: (canvas.height / SHARE_SCALE) * POINTS_PER_PX,
      title,
    })
    return new Blob([pdf as BlobPart], { type: 'application/pdf' })
  }
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('The picture could not be made'))), 'image/png'),
  )
}

/** Whether this device can hand the file to its share sheet (phones, Safari, Edge and Chrome on
 * Windows); never in the desktop app, whose web view has no share sheet. */
export function canShareFile(file: File, inDesktopApp: boolean): boolean {
  return !inDesktopApp && typeof navigator.canShare === 'function' && navigator.canShare({ files: [file] })
}
