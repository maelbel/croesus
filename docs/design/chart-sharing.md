# Design: share a single chart, with "hide amounts"

Status: accepted, open questions settled (see Decisions). Tracks #176. Builds on household sharing (#205,
#206) and the export's file saving (#175).

## Goal

Showing someone one chart today means a screenshot full of amounts. Each Dashboard widget and each
Insights chart gets a **Share** action that makes a clean PNG or PDF of that card alone. A **Hide
amounts** option replaces every figure with dots, while shapes, percentages and dates stay.

Out of scope:
- sharing a whole page or the whole Dashboard;
- a link that others can open: the file is made on your device and goes wherever you send it;
- a permanent "privacy mode" for the app (see 3, "A follow-up");
- the charts on the Cash flow and Liabilities pages (a follow-up issue, see Decisions).

## Where we start

- Every chart is Nuxt UI's `UChart`, drawn in SVG by TanStack Charts. Legends, the figures above a
  chart, and the dates under it are HTML. `NetWorthRings` is hand-drawn SVG.
- The Dashboard has 12 widget types (`WIDGET_CATALOG`), all inside `WidgetCard.vue`. Some have no
  chart: lists, recent valuations, payoff status, and the stat tile without its sparkline.
- On Insights, the Benchmark and Projection sections each have one chart. The Wrappers and Checks
  sections are tables and text.
- Every amount goes through `src/lib/format.ts`: `formatCurrency`, `formatCurrencyRounded` and
  `formatSignedCurrency`. That includes tooltips and axes, which take a `format` callback built from
  those helpers. Percentages go through `formatPercent`, `formatShare` and `formatReturn`, and
  months and counts through i18n.
- The theme is a `dark` / `light` class on `<html>`, and the colours are CSS variables.
- The household scope is in `useScopeStore()`: `scope` is `mine` or `household`, and `available` is
  true when you're in a household.
- `lib/download.ts` (#175) saves a Blob. In a browser it's a normal download. In the desktop app it
  goes through the system Save dialog, via the `save_file` command.
- No image or PDF library is installed in the frontend.

## 1. Where it's offered

- **Dashboard:** a share icon in the header of every widget card, next to the period tabs. It's
  hidden in edit mode. A compact stat tile has no header, so its icon appears on hover or focus,
  in the corner where edit mode puts its remove button. All 12 types get it, charts or not: a list
  of balances is as worth sharing, redacted, as a chart.
- **Insights:** the same icon on the Benchmark and Projection cards.

## 2. The share dialog

The icon opens a modal:

- a **preview** of the file, exactly as it will be saved;
- **Hide amounts**: a switch, off by default;
- **Format**: PNG or PDF;
- the buttons **Download** and, where the device supports it, **Share…** (open question 3).

The file is the card as it is on screen (see Implementation notes for why not an off-screen copy):

- drawn at 2×, at the card's size on screen;
- the current theme, dark or light, including the card background, with a margin around it;
- without its controls: the share icon, period tabs, header links, and on Insights the pickers,
  fields and edit buttons are marked `data-share-hide` and left out, and no field is ever drawn;
- a **caption** under the card (see 4).

## 3. Hide amounts

A single switch in `format.ts`. While it's on, the three currency helpers return `•••• €` (dots plus
the currency symbol, in the locale's position) whatever the value. The switch is a small Pinia
store, so every component that formats an amount redraws when it changes. The preview updates live.

What stays visible: percentages, ratios and returns, dates, months and counts (such as "8.5 months
of runway"), account and category names, and the shape of every line, bar and slice.

What's hidden:
- every amount drawn as text: headline figures, axis ticks, legend values and table cells;
- tooltips, which aren't drawn in the file anyway (there's no hover), but which redact through the
  same helpers.

**Why the switch lives in `format.ts` and not in each chart:** one place covers the 61 components
that show amounts, and the ones added later too. A new widget that bypassed the helpers would be
caught by the test in 6.

**Why the file is an image, even as a PDF:** the PDF embeds the PNG and has no text layer. An
`aria-label`, a `<title>` or a hidden tooltip in the DOM can't leak into the file, because only
pixels are saved. Text in a shared chart doesn't need to be selectable.

**While the dialog is open,** the switch is on for the whole app, so the page behind the dialog
also shows dots. That's harmless, and it's simpler than isolating one subtree. It turns off when
the dialog closes.

**A follow-up, not part of this issue:** a permanent "hide amounts" toggle in the top bar (privacy
mode, for working in public). It would reuse the same switch.

## 4. The caption

One line under the card, in the muted text colour:

- in a household: `Household view · 13 Dec 2026` or `Mine · 13 Dec 2026`;
- otherwise: `13 Dec 2026`. Naming the view would mean nothing to someone who isn't in a
  household;
- with Hide amounts on, `· Amounts hidden` is appended, so the person receiving it knows the dots
  are deliberate;
- a small Croesus mark at the right end.

The caption follows the app language, like the rest of the copy. The date is the day the file is
made. A widget showing a past period already says so in its own header.

## 5. The file

- **Name:** `croesus-<slug>-YYYY-MM-DD.png` (or `.pdf`), with `-household` added in Household view,
  matching the #175 report. The slug is the widget type in kebab case (`trend-chart`, `stat-tile`),
  or `benchmark` / `projection` on Insights: for example `croesus-trend-chart-2026-12-13.png`.
- **PNG:** the 2× picture, with an opaque background in the theme's colour.
- **PDF:** one page the picture's size on screen (a CSS pixel is 0.75 pt; the image itself keeps its
  2× pixels), with the picture embedded as compressed RGB and no text. Its metadata holds a title (the widget title) and
  `Croesus` as the creator.
- **Saving:** `saveFile()` from `lib/download.ts`. In a browser, a download. In the desktop app, the
  system Save dialog. Nothing goes through the server, and nothing is uploaded.

## 6. Tests

- **No amount leaks (acceptance criterion 1).** For each of the 12 widget types and the 2 Insights
  charts, with data that includes amounts with distinctive digits (for example `98 765,43`):
  - mount the share copy with Hide amounts on;
  - collect all of its text, plus every attribute value (`aria-label`, `title`, SVG `<text>`,
    `<title>`, `<desc>`), plus the tooltip rendered by forcing focus on a point;
  - fail if any of the distinctive digits appear, or any currency amount pattern does.

  The same test with Hide amounts off checks the amounts do appear, so it can't pass by rendering
  nothing. A list of every widget type makes a new one without a test fail.
- **Caption (criterion 3):** it names the view only when `scope.available`, and adds "Amounts hidden"
  only when the switch is on. Tested in English and French.
- **Format helpers:** they redact while the switch is on and are unchanged while it's off. The
  percent, date and count helpers never redact.
- **PDF writer** (if hand-written): the file parses (checked with pdf.js, or with a structure check of
  xref offsets, trailer and `/Image` dimensions), and it has one page and no text operators.
- **File names:** slugs, the household suffix and the date.
- **Dark and light, browser and desktop (criterion 2):** not something Vitest can show.
  - Dark and light: checked by hand in the running app, for every widget type in both themes, with
    the PNGs attached to the PR.
  - Desktop app: Rust still isn't installed locally, so the Save dialog path is the one from #175,
    already checked by CI. The capture runs in the web view (WebView2 on Windows, WebKit on macOS
    and Linux). WebKit needs a known retry for images in `foreignObject` (see Risks).

## 7. Risks

- **WebKit and `foreignObject`:** capturing HTML into a canvas goes through an SVG `foreignObject`.
  WebKit, used by the desktop app on macOS and Linux, sometimes paints it blank on the first try.
  The library in open question 1 retries for this. Without the library, we'd have to.
- **Fonts:** the picture has to embed Manrope, or it falls back to a system font. The library
  inlines the web fonts it finds; checked by eye in the running app (Vitest has no fonts).
- **Amounts formatted ahead of time:** a value that formats an amount once and caches the string,
  outside a render, wouldn't redraw when the switch turns on. `widgetSources.ts` pre-formats two
  values today, and neither is an amount: a savings rate and a number of months. The test in 6
  catches any future case.

## Implementation notes

- **The card on screen, not an off-screen copy.** A copy would have had to repeat each widget's own
  state (the trend chart's period, the projection's horizon, the benchmark's account) and the charts
  wouldn't re-layout at another width when cloned. So the picture is the card itself
  (`modern-screenshot`'s `domToCanvas`, with a `filter` that drops `[data-share-hide]` and fields),
  and the caption is drawn under it on a second canvas (`lib/chartShare.ts`). The file's width is the
  card's on-screen width.
- **Hide amounts** is `stores/amounts.ts`, read by `formatAmount()` in `format.ts`: the figures and
  the sign become `••••`, the currency symbol keeps its place (`€••••`, `•••• €`). Charts redraw from
  the store, tooltips included (checked by the component test). The dialog waits two frames after
  switching before taking the picture.
- **PDF:** `lib/imagePdf.ts`, six objects (catalog, pages, page, content, image, info). The pixels
  are compressed with the browser's `CompressionStream('deflate')`, which is the zlib stream
  `FlateDecode` expects.
- **Component tests:** `vitest.config.ts` now has two projects: `unit` (as before) and `components`
  (`tests/components/`, with the Vue and Nuxt UI plugins, mounted inside `UApp` with the app's
  routes). `hideAmounts.spec.ts` mounts every widget type and source (19 cases) and both Insights
  charts, in English and French, opens each chart's tooltip from the keyboard, and reads the text and
  worded attributes the picture would hold. Text kept for screen readers only (clipped to nothing,
  like the chart tooltips' raw-value copy) is skipped, since it's never drawn. Removing redaction from
  one helper makes 8 cases fail.
- **Checked in the running app** (Brave, through Playwright, on copies of the throwaway seed): every
  Dashboard widget with and without amounts in light and dark, both Insights charts, a PNG and a PDF
  downloaded and opened, and the Household caption (signed in, in a household).
- **Desktop app:** not run (no Rust locally). Saving goes through the #175 `save_file` command;
  Share… is not offered there.

## Decisions

All four recommendations were accepted (2026-12-13): `modern-screenshot` (4.7.0, MIT, no
dependencies) for the image, a hand-written image-only PDF, Share… where the device supports it
(no Copy image), and the Dashboard and Insights charts only. What was weighed:

1. **How the card becomes an image.**
   - **Recommended:** `modern-screenshot`, about 10 kB gzipped, MIT, no dependencies. It draws a DOM
     node to a canvas through `foreignObject`, inlining styles, CSS variables and web fonts, and it
     handles the WebKit retry.
   - Alternatives:
     - `html-to-image`: similar, older, and maintained less often.
     - Our own SVG-to-canvas code: only the charts would be easy. The HTML legends, figures and
       fonts are the hard part, and we'd be rewriting that library.
2. **How the PDF is made.**
   - **Recommended:** a small hand-written writer, about 60 lines in `lib/imagePdf.ts`. One page, one
     image, no fonts or text. The PNG is embedded as `/FlateDecode` image data, with its alpha
     dropped since the background is opaque.
   - Alternative: `jsPDF`, about 100 kB gzipped and loaded only when someone picks PDF. It's a lot
     of library for one image.
3. **Share… as well as Download.**
   - **Recommended:** yes, where `navigator.canShare({ files })` is true (phones, Safari, Edge and
     Chrome on Windows). It opens the system share sheet with the file. The button is simply
     missing elsewhere, including the desktop app.
   - Alternative: also offer "Copy image" to the clipboard. That's handy for pasting into a chat,
     but the clipboard API with images is uneven in WebKit.
4. **Which charts.**
   - **Recommended:** the Dashboard's 12 widget types plus the Insights Benchmark and Projection
     charts, as the issue says.
   - Alternative: also the Cash flow projection, the Liabilities balance history and the Cash flow
     page's charts. They'd reuse the same dialog, at the cost of one more test case each. They could
     also be a follow-up issue.
