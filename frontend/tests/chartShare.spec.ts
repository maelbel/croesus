import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { inflateSync } from 'node:zlib'
import { i18n } from '../src/i18n'
import { HIDDEN_AMOUNT, formatCurrency, formatCurrencyRounded, formatDate, formatPercent, formatShare, formatSignedCurrency } from '../src/lib/format'
import { formatReturn } from '../src/lib/benchmark'
import { canShareFile, shareCaption, shareIncludes, shareName, shareSlug } from '../src/lib/chartShare'
import { canvasRgb, imagePdf } from '../src/lib/imagePdf'
import { useAmountsStore } from '../src/stores/amounts'

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
})

describe('hide amounts', () => {
  it('leaves amounts alone while off', () => {
    expect(formatCurrency(98765.43, 'EUR')).toBe('€98,765.43')
    expect(formatCurrencyRounded(98765.43, 'EUR')).toBe('€98,765')
    expect(formatSignedCurrency(-6.4, 'EUR')).toBe('−€6.40')
  })

  it('turns every currency amount into dots, the symbol in its place for the locale', () => {
    useAmountsStore().setHidden(true)
    expect(formatCurrency(98765.43, 'EUR')).toBe(`€${HIDDEN_AMOUNT}`)
    expect(formatCurrency(-98765.43, 'USD')).toBe(`$${HIDDEN_AMOUNT}`)
    expect(formatCurrencyRounded('98765.43', 'CHF')).toBe(`CHF ${HIDDEN_AMOUNT}`)
    expect(formatSignedCurrency(2450, 'EUR')).toBe(`€${HIDDEN_AMOUNT}`)
    expect(formatSignedCurrency(-6.4, 'EUR')).toBe(`€${HIDDEN_AMOUNT}`)
    i18n.global.locale.value = 'fr'
    expect(formatCurrency(98765.43, 'EUR')).toBe(`${HIDDEN_AMOUNT} €`)
  })

  it('keeps percentages, returns and dates', () => {
    useAmountsStore().setHidden(true)
    expect(formatPercent(0.123)).toBe('+12.3%')
    expect(formatShare(0.2325)).toBe('23%')
    expect(formatReturn(0.054)).toContain('5.4')
    expect(formatDate('2026-12-13T12:00:00')).toBe('Dec 13, 2026')
  })

  it('is redrawn: the store is reactive', () => {
    const amounts = useAmountsStore()
    amounts.setHidden(true)
    expect(amounts.hidden).toBe(true)
    amounts.setHidden(false)
    expect(formatCurrency(1, 'EUR')).toBe('€1.00')
  })
})

describe('the file name', () => {
  it('names the widget in kebab case', () => {
    expect(shareSlug('trendChart')).toBe('trend-chart')
    expect(shareSlug('netWorthRings')).toBe('net-worth-rings')
    expect(shareSlug('benchmark')).toBe('benchmark')
  })

  it('says Household only in Household view, in a household', () => {
    expect(shareName('trend-chart', 'household', true, '2026-12-13', 'png')).toBe('croesus-trend-chart-household-2026-12-13.png')
    expect(shareName('trend-chart', 'mine', true, '2026-12-13', 'pdf')).toBe('croesus-trend-chart-2026-12-13.pdf')
    expect(shareName('trend-chart', 'household', false, '2026-12-13', 'png')).toBe('croesus-trend-chart-2026-12-13.png')
  })
})

describe('the caption', () => {
  const text = (lang: 'en' | 'fr') => {
    i18n.global.locale.value = lang
    return {
      household: i18n.global.t('shareChart.captionHousehold'),
      mine: i18n.global.t('shareChart.captionMine'),
      hidden: i18n.global.t('shareChart.captionHidden'),
    }
  }

  it('names the view in a household', () => {
    expect(shareCaption(text('en'), 'household', true, 'Dec 13, 2026', false)).toBe('Household view · Dec 13, 2026')
    expect(shareCaption(text('en'), 'mine', true, 'Dec 13, 2026', false)).toBe('Mine · Dec 13, 2026')
    expect(shareCaption(text('fr'), 'household', true, '13 déc. 2026', false)).toBe('Vue Foyer · 13 déc. 2026')
    expect(shareCaption(text('fr'), 'mine', true, '13 déc. 2026', false)).toBe('Moi · 13 déc. 2026')
  })

  it("doesn't outside a household, where it would mean nothing", () => {
    expect(shareCaption(text('en'), 'mine', false, 'Dec 13, 2026', false)).toBe('Dec 13, 2026')
  })

  it('says amounts are hidden', () => {
    expect(shareCaption(text('en'), 'household', true, 'Dec 13, 2026', true)).toBe('Household view · Dec 13, 2026 · Amounts hidden')
    expect(shareCaption(text('fr'), 'mine', false, '13 déc. 2026', true)).toBe('13 déc. 2026 · Montants masqués')
  })
})

describe('what goes into the picture', () => {
  it('leaves out controls and fields', () => {
    const root = document.createElement('div')
    root.innerHTML = '<span>Net worth</span><div data-share-hide><button>7D</button></div><input value="98765"><select></select><textarea></textarea>'
    const [text, controls, input, select, textarea] = Array.from(root.children)
    expect(shareIncludes(text!)).toBe(true)
    expect(shareIncludes(text!.firstChild!)).toBe(true)
    expect(shareIncludes(controls!)).toBe(false)
    expect(shareIncludes(input!)).toBe(false)
    expect(shareIncludes(select!)).toBe(false)
    expect(shareIncludes(textarea!)).toBe(false)
  })
})

describe('the share sheet', () => {
  const file = new File(['x'], 'a.png', { type: 'image/png' })

  it('is offered where the device can share the file', () => {
    vi.stubGlobal('navigator', { canShare: () => true })
    expect(canShareFile(file, false)).toBe(true)
    vi.unstubAllGlobals()
  })

  it('is not in the desktop app, nor where files can’t be shared', () => {
    vi.stubGlobal('navigator', { canShare: () => true })
    expect(canShareFile(file, true)).toBe(false)
    vi.stubGlobal('navigator', { canShare: () => false })
    expect(canShareFile(file, false)).toBe(false)
    vi.stubGlobal('navigator', {})
    expect(canShareFile(file, false)).toBe(false)
    vi.unstubAllGlobals()
  })
})

describe('the PDF', () => {
  const latin1 = (bytes: Uint8Array) => Array.from(bytes, (b) => String.fromCharCode(b)).join('')
  const data = new Uint8Array([120, 156, 99, 0, 0, 0, 1, 0, 1])
  const pdf = imagePdf({ data, width: 1440, height: 800, pageWidth: 540, pageHeight: 300, title: 'Net worth · Valeur nette' })
  const text = latin1(pdf)

  it('is a PDF with one page and one image filling it', () => {
    expect(text.startsWith('%PDF-1.4\n')).toBe(true)
    expect(text.trimEnd().endsWith('%%EOF')).toBe(true)
    expect(text.match(/\/Type \/Page\b/g)).toHaveLength(1)
    expect(text).toContain('/MediaBox [0 0 540 300]')
    expect(text).toContain('/Width 1440 /Height 800 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length 9')
    expect(text).toContain('q 540 0 0 300 0 0 cm /Im0 Do Q')
  })

  it('has no text: no font and no text operator', () => {
    expect(text).not.toContain('/Font')
    expect(text).not.toMatch(/\bBT\b/)
    expect(text).not.toMatch(/\bTj\b|\bTJ\b/)
  })

  it('embeds the picture bytes as they are', () => {
    const start = text.indexOf('stream\n', text.indexOf('/Subtype /Image')) + 'stream\n'.length
    expect(Array.from(pdf.slice(start, start + data.length))).toEqual(Array.from(data))
  })

  it('has a cross-reference table pointing at every object', () => {
    const xref = Number(text.match(/startxref\n(\d+)\n/)![1])
    expect(text.slice(xref, xref + 4)).toBe('xref')
    const offsets = [...text.slice(xref).matchAll(/^(\d{10}) 00000 n $/gm)].map((match) => Number(match[1]))
    expect(offsets).toHaveLength(6)
    offsets.forEach((offset, index) => expect(text.slice(offset).startsWith(`${index + 1} 0 obj\n`)).toBe(true))
    expect(text).toContain('/Size 7 /Root 1 0 R /Info 6 0 R')
  })

  it('carries its title in any language', () => {
    const title = text.match(/\/Title <FEFF([0-9A-F]+)>/)![1]!
    const decoded = String.fromCharCode(...title.match(/.{4}/g)!.map((unit) => parseInt(unit, 16)))
    expect(decoded).toBe('Net worth · Valeur nette')
  })

  it("takes the canvas's pixels without their alpha, compressed", async () => {
    const pixels = new Uint8ClampedArray([10, 20, 30, 255, 40, 50, 60, 128])
    const canvas = {
      width: 2,
      height: 1,
      getContext: () => ({ getImageData: () => ({ data: pixels }) }),
    } as unknown as HTMLCanvasElement
    const rgb = await canvasRgb(canvas)
    expect(Array.from(inflateSync(rgb))).toEqual([10, 20, 30, 40, 50, 60])
  })
})
