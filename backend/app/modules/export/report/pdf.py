"""Lays the net worth report out as a PDF with ReportLab (see docs/design/export.md, section 3).

A4 portrait, 15 mm margins, Manrope embedded, the app's colours: the accent for net worth and the
largest share, a scale of greys for the rest. Pages: cover and summary, breakdown by account type
and the accounts, history, loans (only with loans). Without charts each chart is a table.
"""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.household import Scope
from app.modules.export.report.figures import HistoryPoint, ReportFigures
from app.modules.export.report.text import Lang, Words

_FONTS = Path(__file__).parent / "fonts"
FONT, BOLD = "Manrope", "Manrope-Bold"

INK = colors.HexColor("#0b0b0c")
MUTED = colors.HexColor("#6b6b75")
HAIRLINE = colors.HexColor("#e4e4e7")
ACCENT = colors.HexColor("#0b6b50")
LOGO = colors.HexColor("#4fd1a5")
WARNING = colors.HexColor("#9a3412")
# The app's donut: the accent, then the text colour at 62, 46, 33, 23 and 15 % on white.
PALETTE = [ACCENT, *(colors.Color(*(1 - share * (1 - c) for c in (0.043, 0.043, 0.047))) for share in
                     (0.62, 0.46, 0.33, 0.23, 0.15))]
MAX_SLICES = len(PALETTE)

MARGIN = 15 * mm
WIDTH = A4[0] - 2 * MARGIN


def _register_fonts() -> None:
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(_FONTS / "Manrope-Regular.ttf")))
        pdfmetrics.registerFont(TTFont(BOLD, str(_FONTS / "Manrope-Bold.ttf")))
        pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def _style(name: str, size: float, font: str = FONT, color=INK, leading: float | None = None, **extra) -> ParagraphStyle:
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading or size * 1.3, textColor=color, **extra)


BODY = _style("body", 9)
SMALL = _style("small", 7.5, color=MUTED)
CELL = _style("cell", 8.5)
CELL_RIGHT = _style("cellRight", 8.5, alignment=TA_RIGHT)
HEAD = _style("head", 7.5, BOLD, MUTED)
HEAD_RIGHT = _style("headRight", 7.5, BOLD, MUTED, alignment=TA_RIGHT)
H1 = _style("h1", 26, BOLD, leading=32)
H2 = _style("h2", 15, BOLD, spaceBefore=4, spaceAfter=8)
H3 = _style("h3", 10.5, BOLD, spaceBefore=10, spaceAfter=4)
LEAD = _style("lead", 12, leading=17)
NOTE = _style("note", 8.5, color=WARNING)
BAND = _style("band", 8.5, BOLD)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _p(text: str, style: ParagraphStyle = CELL) -> Paragraph:
    return Paragraph(_escape(text), style)


class _NumberedCanvas(Canvas):
    """Draws the footer once the page count is known."""

    footer: str = ""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._pages: list[dict] = []

    def showPage(self) -> None:
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        for number, page in enumerate(self._pages, start=1):
            self.__dict__.update(page)
            self.setFont(FONT, 7.5)
            self.setFillColor(MUTED)
            self.drawString(MARGIN, 9 * mm, self.footer.format(page=number, pages=len(self._pages)))
            super().showPage()
        super().save()


def _logo(size: float = 11 * mm) -> Drawing:
    """The app's mark: three bars on a rounded square."""
    scale = size / 28
    drawing = Drawing(size, size)
    drawing.add(Rect(0, 0, size, size, rx=9 * scale, ry=9 * scale, fillColor=LOGO, strokeColor=None))
    for x, top in ((8, 13.2), (14, 8.5), (20, 15.3)):
        drawing.add(Line(x * scale, (28 - 19.5) * scale, x * scale, (28 - top) * scale, strokeColor=INK,
                         strokeWidth=2.6 * scale, strokeLineCap=1))
    return drawing


def _table(rows: list[list], widths: list[float], totals: tuple[int, ...] = (),
           subtotals: tuple[int, ...] = ()) -> Table:
    """A plain table: a header row and hairlines. Cells carry their own alignment."""
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, HAIRLINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    for row in subtotals:
        style.append(("BACKGROUND", (0, row), (-1, row), colors.HexColor("#f4f4f5")))
    for row in totals:
        style.append(("LINEABOVE", (0, row), (-1, row), 0.6, INK))
    table.setStyle(TableStyle(style))
    return table


class _Report:
    def __init__(self, figures: ReportFigures, words: Words, charts: bool) -> None:
        self.f = figures
        self.w = words
        self.charts = charts

    def money(self, value: Decimal, currency: str | None = None, signed: bool = False) -> str:
        return self.w.money(value, currency or self.f.currency, signed)

    def num(self, text: str, bold: bool = False) -> Paragraph:
        return _p(text, _style("numBold", 8.5, BOLD, alignment=TA_RIGHT) if bold else CELL_RIGHT)

    @property
    def household(self) -> bool:
        return self.f.scope == Scope.HOUSEHOLD

    # --- Page 1: cover and summary

    def cover(self) -> list:
        w, f = self.w, self.f
        story: list = [_logo(), Spacer(1, 14 * mm), _p(w("title"), H1), Spacer(1, 3 * mm)]
        if self.household:
            name = w("household_named", name=f.household_name) if f.household_name else w("household")
            story += [_p(f"{name} — {', '.join(f.members)}", LEAD), _p(w("household_note"), BODY)]
        else:
            story.append(_p(f.person, LEAD))
        story += [Spacer(1, 2 * mm), _p(w("as_of", date=w.date(f.as_of), currency=f.currency), SMALL),
                  Spacer(1, 12 * mm)]

        big = _style("big", 22, BOLD, leading=28, alignment=TA_RIGHT)
        mid = _style("mid", 13, leading=18, alignment=TA_RIGHT)
        label = _style("label", 10, FONT, MUTED, leading=14)
        rows = [
            [_p(w("net_worth"), _style("labelBig", 12, BOLD, leading=28)), _p(self.money(f.net_worth), big)],
            [_p(w("assets"), label), _p(self.money(f.assets), mid)],
            [_p(w("loans"), label), _p(self.money(f.loans_total), mid)],
        ]
        if f.change_12_months is not None:
            change = self.money(f.change_12_months, signed=True)
            if f.change_12_months_ratio is not None:
                change += f" ({w.percent(f.change_12_months_ratio, signed=True)})"
            rows.append([_p(w("over_12_months"), label), _p(change, mid)])
        summary = Table(rows, colWidths=[WIDTH * 0.45, WIDTH * 0.55], hAlign="LEFT")
        summary.setStyle(TableStyle([
            ("LINEABOVE", (0, 0), (-1, 0), 0.8, INK),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, HAIRLINE),
            ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(summary)
        if f.left_out:
            story += [Spacer(1, 6 * mm), _p(w("left_out", names=", ".join(f.left_out)), NOTE)]
        return story

    # --- Page 2: breakdown and accounts

    def slices(self) -> list[tuple[str, Decimal]]:
        """Positive totals by type, the tail folded into "Other types" past MAX_SLICES."""
        positive = [(self.w.account_type(t.type), t.value) for t in self.f.by_type if t.value > 0]
        if len(positive) <= MAX_SLICES:
            return positive
        head, tail = positive[: MAX_SLICES - 1], positive[MAX_SLICES - 1:]
        return [*head, (self.w("other_types"), sum((value for _, value in tail), Decimal(0)))]

    def breakdown(self) -> list:
        w = self.w
        story: list = [_p(w("by_type"), H2)]
        rows = [[_p(w("type"), HEAD), _p(w("value"), HEAD_RIGHT), _p(w("share"), HEAD_RIGHT)]]
        rows += [[_p(w.account_type(t.type)), self.num(self.money(t.value)), self.num(w.percent(t.share))]
                 for t in self.f.by_type]
        if not self.charts or not self.slices():
            story.append(_table(rows, [WIDTH * 0.5, WIDTH * 0.3, WIDTH * 0.2]))
            return story

        slices = self.slices()
        total = sum((value for _, value in slices), Decimal(0))
        size = 52 * mm
        drawing = Drawing(size, size)
        pie = Pie()
        pie.x = pie.y = 0
        pie.width = pie.height = size
        pie.data = [float(value) for _, value in slices]
        pie.innerRadiusFraction = 0.58
        pie.simpleLabels = 1
        pie.labels = None
        pie.slices.strokeColor = colors.white
        pie.slices.strokeWidth = 1.2
        pie.startAngle = 90
        pie.direction = "clockwise"
        for i in range(len(slices)):
            pie.slices[i].fillColor = PALETTE[i]
        drawing.add(pie)

        legend = [[_p(""), _p(w("type"), HEAD), _p(w("value"), HEAD_RIGHT), _p(w("share"), HEAD_RIGHT)]]
        for i, (name, value) in enumerate(slices):
            swatch = Drawing(3 * mm, 3 * mm)
            swatch.add(Rect(0, 0, 3 * mm, 3 * mm, rx=0.6 * mm, ry=0.6 * mm, fillColor=PALETTE[i], strokeColor=None))
            legend.append([swatch, _p(name), self.num(self.money(value)), self.num(w.percent(value / total))])
        legend_table = _table(legend, [6 * mm, 50 * mm, 34 * mm, 18 * mm])
        layout = Table([[drawing, legend_table]], colWidths=[size + 10 * mm, WIDTH - size - 10 * mm], hAlign="LEFT")
        layout.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(layout)
        return story

    def accounts(self) -> list:
        """Every account, by type in the breakdown's order: a band per type with its subtotal."""
        w, f = self.w, self.f
        head = [_p(w("account"), HEAD), _p(w("institution"), HEAD)]
        if self.household:
            head.append(_p(w("owner"), HEAD))
        head += [_p(w("latest_value"), HEAD), _p(w("value_own_currency"), HEAD_RIGHT),
                 _p(w("value_reference", currency=f.currency), HEAD_RIGHT)]
        widths = [0.3, 0.2, 0.14, 0.18, 0.18] if not self.household else [0.24, 0.16, 0.12, 0.12, 0.18, 0.18]
        rows: list[list] = [head]
        bands: list[int] = []
        blank = [_p("")] * (len(head) - 2)
        ranked = [t.type for t in f.by_type]
        kinds = sorted(dict.fromkeys(line.type for line in f.accounts),
                       key=lambda kind: ranked.index(kind) if kind in ranked else len(ranked))
        for kind in kinds:
            lines = [line for line in f.accounts if line.type == kind]
            subtotal = sum((line.converted for line in lines if line.converted is not None), Decimal(0))
            bands.append(len(rows))
            rows.append([_p(w.account_type(kind), BAND), *blank, self.num(self.money(subtotal), bold=True)])
            for line in lines:
                cells = [_p(line.name), _p(line.institution or "")]
                if self.household:
                    cells.append(_p(line.owner or ""))
                cells += [
                    _p(w.short_date(line.latest_date) if line.latest_date else w("no_value"), CELL),
                    self.num(self.money(line.value, line.currency) if line.value is not None else "—"),
                    self.num(self.money(line.converted) if line.converted is not None else "—"),
                ]
                rows.append(cells)
        rows.append([_p(w("total"), BAND), *blank, self.num(self.money(f.assets), bold=True)])
        return [_p(w("accounts"), H3),
                _table(rows, [WIDTH * x for x in widths], totals=(len(rows) - 1,), subtotals=tuple(bands))]

    # --- Page 3: history

    def history(self) -> list:
        w, f = self.w, self.f
        story: list = [_p(w("history"), H2)]
        if not f.history:
            return [*story, _p(w("history_empty"), BODY)]
        if self.charts and len(f.history) > 1:
            story += [self.history_chart(), Spacer(1, 4 * mm), self.history_legend()]
        else:
            story += self.history_tables()
        story += [Spacer(1, 6 * mm), _p(w("history_note"), SMALL)]
        return story

    def history_chart(self) -> Drawing:
        points = self.f.history
        return self.line_chart(
            [[(p.date, p.net_worth) for p in points], [(p.date, p.assets) for p in points],
             [(p.date, p.loans) for p in points]],
            [(ACCENT, 2.2, None), (MUTED, 1, None), (MUTED, 1, (2, 2))],
            height=95 * mm,
        )

    def line_chart(self, series: list[list[tuple[date, Decimal]]], strokes: list[tuple], height: float) -> Drawing:
        """Lines over time: a year per label over two years or more, a quarter under that."""
        drawing = Drawing(WIDTH, height)
        plot = LinePlot()
        plot.x, plot.y = 22 * mm, 10 * mm
        plot.width, plot.height = WIDTH - 24 * mm, height - 16 * mm
        plot.data = [[(day.toordinal(), float(value)) for day, value in line] for line in series]
        for i, (color, width, dash) in enumerate(strokes):
            plot.lines[i].strokeColor = color
            plot.lines[i].strokeWidth = width
            if dash:
                plot.lines[i].strokeDashArray = dash

        first = min(line[0][0] for line in series)
        last = max(line[-1][0] for line in series)
        years = [date(year, 1, 1) for year in range(first.year + 1, last.year + 1)]
        if len(years) >= 2:
            ticks, label = years, lambda day: str(day.year)
        else:
            quarters = [date(y, m, 1) for y in range(first.year, last.year + 1) for m in (1, 4, 7, 10)]
            ticks, label = [d for d in quarters if first < d <= last] or [last], self.w.month
        plot.xValueAxis.valueMin, plot.xValueAxis.valueMax = first.toordinal(), last.toordinal()
        plot.xValueAxis.valueSteps = [day.toordinal() for day in ticks]
        plot.xValueAxis.labelTextFormat = lambda x: label(date.fromordinal(int(x)))
        plot.xValueAxis.tickDown = 2
        low = min(float(value) for line in series for _, value in line)
        if low >= 0:
            plot.yValueAxis.valueMin = 0
        plot.yValueAxis.rangeRound = "both"
        plot.yValueAxis.labelTextFormat = lambda y: ("-" if y < 0 else "") + self.w.number(Decimal(str(y)), 0)
        plot.yValueAxis.visibleGrid = True
        plot.yValueAxis.gridStrokeColor = HAIRLINE
        plot.yValueAxis.gridStrokeWidth = 0.3
        for axis in (plot.xValueAxis, plot.yValueAxis):
            axis.labels.fontName = FONT
            axis.labels.fontSize = 7
            axis.labels.fillColor = MUTED
            axis.strokeColor = HAIRLINE
        drawing.add(plot)
        drawing.add(String(0, height - 4 * mm, self.f.currency, fontName=FONT, fontSize=7, fillColor=MUTED))
        return drawing

    def history_legend(self) -> Table:
        w, last = self.w, self.f.history[-1]
        cells = [
            *self.mark(ACCENT, f"{w('net_worth')} · {self.money(last.net_worth)}"),
            *self.mark(MUTED, f"{w('assets')} · {self.money(last.assets)}"),
            *self.mark(MUTED, f"{w('loans')} · {self.money(last.loans)}", dash=(2, 2)),
        ]
        legend = Table([cells], colWidths=[10 * mm, WIDTH / 3 - 10 * mm] * 3, hAlign="LEFT")
        legend.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        return legend

    def history_tables(self) -> list:
        w, points = self.w, self.f.history
        year_ends = [p for p in points if p.date.month == 12 and p.date.day == 31 and p.date != self.f.as_of]
        recent = points[-13:]

        def table(selected: list[HistoryPoint], label) -> Table:
            rows = [[_p(w("date"), HEAD), _p(w("assets"), HEAD_RIGHT), _p(w("loans"), HEAD_RIGHT),
                     _p(w("net_worth"), HEAD_RIGHT), _p(w("change"), HEAD_RIGHT)]]
            previous: HistoryPoint | None = None
            for point in selected:
                change = self.money(point.net_worth - previous.net_worth, signed=True) if previous else ""
                rows.append([_p(label(point.date)), self.num(self.money(point.assets)),
                             self.num(self.money(point.loans)), self.num(self.money(point.net_worth)),
                             self.num(change)])
                previous = point
            return _table(rows, [WIDTH * x for x in (0.2, 0.2, 0.2, 0.2, 0.2)])

        story: list = []
        if year_ends:
            story += [_p(w("year_ends"), H3), table(year_ends, lambda d: str(d.year))]
        story += [_p(w("last_12_months"), H3), table(recent, w.month)]
        return story

    # --- Page 4: loans

    def loans(self) -> list:
        w, f = self.w, self.f
        head = [_p(w("loan"), HEAD), _p(w("type"), HEAD)]
        if self.household:
            head.append(_p(w("owner"), HEAD))
        head += [_p(w("initial"), HEAD_RIGHT), _p(w("remaining"), HEAD_RIGHT), _p(w("monthly"), HEAD_RIGHT),
                 _p(w("rate"), HEAD_RIGHT), _p(w("ends"), HEAD_RIGHT)]
        rows: list[list] = [head]
        for loan in f.loans:
            cells = [_p(loan.name), _p(w.loan_type(loan.type))]
            if self.household:
                cells.append(_p(loan.owner or ""))
            cells += [
                self.num(self.money(loan.initial, loan.currency)),
                self.num(self.money(loan.remaining, loan.currency)),
                self.num(self.money(loan.monthly, loan.currency) if loan.monthly is not None else "—"),
                self.num(w.rate(loan.rate) if loan.rate is not None else "—"),
                self.num(w.month(loan.end_date) if loan.end_date else "—"),
            ]
            rows.append(cells)
        blank = [_p("")] * (len(head) - 5)
        rows.append([_p(f"{w('total')} · {f.currency}", BAND), *blank,
                     self.num(self.money(f.loans_total), bold=True), _p(""), _p(""), _p("")])
        widths = [0.22, 0.17, 0.15, 0.15, 0.13, 0.08, 0.1] if not self.household else \
            [0.18, 0.14, 0.1, 0.14, 0.14, 0.12, 0.08, 0.1]
        story: list = [_p(w("loans"), H2), _table(rows, [WIDTH * x for x in widths], totals=(len(rows) - 1,))]
        charted = [loan for loan in f.loans if len(loan.balances) > 1]
        if self.charts and charted:
            story += [CondPageBreak(80 * mm), _p(w("loan_balances"), H3), self.loan_chart(charted)]
        return story

    def loan_chart(self, loans) -> KeepTogether:
        colors_ = [PALETTE[i % len(PALETTE)] for i in range(len(loans))]
        drawing = self.line_chart([loan.balances for loan in loans], [(c, 1.6, None) for c in colors_], 70 * mm)
        legend = [cell for loan, color in zip(loans, colors_, strict=True) for cell in self.mark(color, loan.name)]
        per_row = 3
        rows = [legend[i:i + per_row * 2] for i in range(0, len(legend), per_row * 2)]
        rows[-1] += [_p("")] * (per_row * 2 - len(rows[-1]))
        table = Table(rows, colWidths=[10 * mm, WIDTH / per_row - 10 * mm] * per_row, hAlign="LEFT")
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        return KeepTogether([drawing, Spacer(1, 2 * mm), table])

    @staticmethod
    def mark(color, label: str, dash=None) -> list:
        """A legend entry: a stroke of the line's colour, then its label."""
        drawing = Drawing(8 * mm, 3 * mm)
        drawing.add(Line(0, 1.5 * mm, 8 * mm, 1.5 * mm, strokeColor=color, strokeWidth=1 if dash else 2,
                         strokeDashArray=dash))
        return [drawing, _p(label, SMALL)]

    def story(self) -> list:
        story = [*self.cover(), PageBreak(), *self.breakdown(), Spacer(1, 4 * mm), *self.accounts(), PageBreak(),
                 *self.history()]
        if self.f.loans:
            story += [PageBreak(), *self.loans()]
        return story


def render_report(figures: ReportFigures, lang: Lang, charts: bool) -> bytes:
    _register_fonts()
    words = Words(lang)
    buffer = io.BytesIO()
    title = words("title")
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=18 * mm,
        title=title, author=words("author"), creator="Croesus", subject=title, lang=lang.value,
    )

    class Footer(_NumberedCanvas):
        footer = words("footer", date=words.date(figures.as_of), page="{page}", pages="{pages}")

    document.build(_Report(figures, words, charts).story(), canvasmaker=Footer)
    return buffer.getvalue()

