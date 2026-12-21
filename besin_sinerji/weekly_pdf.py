from __future__ import annotations

import csv
import io
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from besin_sinerji.response.format import amount, capitalize, number
from besin_sinerji.weekly import MEAL_SLOTS, SLOT_LABELS, LoggedMeal, WeekReport

THEME = colors.Color(16 / 255, 71 / 255, 82 / 255)
TINT = colors.Color(234 / 255, 243 / 255, 244 / 255)
RULE = colors.Color(196 / 255, 214 / 255, 217 / 255)
FONT_CANDIDATES = (
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
)


def _fonts() -> tuple[str, str]:
    if "BSRegular" in pdfmetrics.getRegisteredFontNames():
        return "BSRegular", "BSBold"
    for regular, bold in FONT_CANDIDATES:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("BSRegular", regular))
            pdfmetrics.registerFont(TTFont("BSBold", bold))
            return "BSRegular", "BSBold"
    return "Helvetica", "Helvetica-Bold"


def date_text(day) -> str:
    return day.strftime("%d.%m.%Y")


def period_text(report: WeekReport) -> str:
    return f"{date_text(report.start)} – {date_text(report.end)}"


def food_text(meal: LoggedMeal) -> str:
    parts = [capitalize(f.label) if f.amount_g is None else f"{capitalize(f.label)} ({number(f.amount_g, 0)} g)" for f in meal.foods]
    return ", ".join(parts) or meal.text


def slot_text(meals: tuple[LoggedMeal, ...]) -> str:
    return "; ".join(food_text(m) for m in meals)


def build_pdf(report: WeekReport, owner: str, disclaimer: str = "") -> bytes:
    regular, bold = _fonts()
    base = ParagraphStyle("base", fontName=regular, fontSize=8.5, leading=11)
    head = ParagraphStyle("head", parent=base, fontName=bold, textColor=colors.white)
    strong = ParagraphStyle("strong", parent=base, fontName=bold)
    right = ParagraphStyle("right", parent=base, alignment=TA_RIGHT)
    head_right = ParagraphStyle("head_right", parent=head, alignment=TA_RIGHT)
    title = ParagraphStyle("title", parent=base, fontName=bold, fontSize=20, leading=24, textColor=THEME)
    sub = ParagraphStyle("sub", parent=base, fontSize=10, leading=13, textColor=colors.HexColor("#4f6a70"))
    section = ParagraphStyle("section", parent=base, fontName=bold, fontSize=13, leading=16, textColor=THEME, spaceBefore=8)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Haftalık beslenme raporu {period_text(report)}",
    )
    width = doc.width

    def styled(table: Table) -> Table:
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), THEME),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.5, RULE),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, TINT]),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return table

    summary = (
        f"{report.meal_count} öğün, {report.logged_days} gün kayıt · Haftalık enerji {number(report.kcal_total, 0)} kcal · "
        f"Günlük ortalama {number(report.kcal_average, 0)} kcal"
    )
    if report.kcal_range:
        low, high = report.kcal_range
        summary += f" (günlük ihtiyaç {number(low, 0)}–{number(high, 0)} kcal)"
    story = [
        Paragraph("Haftalık beslenme raporu", title),
        Paragraph(f"{escape(owner)} · {period_text(report)}", sub),
        Spacer(1, 4),
        Paragraph(summary, base),
        Paragraph("Öğünler", section),
    ]

    rows = [[Paragraph("Gün", head)] + [Paragraph(SLOT_LABELS[s], head) for s in MEAL_SLOTS] + [Paragraph("Enerji", head_right)]]
    for day in report.days:
        rows.append(
            [Paragraph(f"{day.name}<br/>{date_text(day.day)}", strong)]
            + [Paragraph(escape(slot_text(day.slots[s])) or "–", base) for s in MEAL_SLOTS]
            + [Paragraph(f"{number(day.kcal, 0)} kcal" if day.meal_count else "–", right)]
        )
    slot_width = (width - 30 * mm - 22 * mm) / len(MEAL_SLOTS)
    story.append(styled(Table(rows, colWidths=[30 * mm] + [slot_width] * len(MEAL_SLOTS) + [22 * mm], repeatRows=1)))

    story.append(Paragraph("Haftalık vitamin ve mineral alımı", section))
    rows = [
        [Paragraph("Besin ögesi", head)]
        + [Paragraph(t, head_right) for t in ("Haftalık toplam", "Günlük ortalama", "Günlük hedef", "Hedefe göre")]
    ]
    for n in report.nutrients:
        mark = "*" if n.is_partial else ""
        rows.append(
            [
                Paragraph(escape(n.name), strong),
                Paragraph(amount(n.total, n.unit) + mark, right),
                Paragraph(amount(n.daily_average, n.unit), right),
                Paragraph(amount(n.target, n.unit), right),
                Paragraph(f"%{number(n.percent, 0)}", right),
            ]
        )
    story.append(styled(Table(rows, colWidths=[width * 0.32] + [width * 0.17] * 4, repeatRows=1)))
    notes = ["Günlük ortalama, öğün kaydı olan günlere göre hesaplandı."]
    if any(n.is_partial for n in report.nutrients):
        notes.append("* Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.")
    if disclaimer:
        notes.append(disclaimer)
    story += [Spacer(1, 6)] + [Paragraph(escape(n), sub) for n in notes]
    doc.build(story)
    return buffer.getvalue()


def build_csv(report: WeekReport) -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["Gün", "Tarih", "Öğün", "Saat", "Yazılan", "Besinler", "Enerji (kcal)"])
    for day in report.days:
        for slot in MEAL_SLOTS:
            for meal in day.slots[slot]:
                kcal = "" if meal.kcal is None else number(meal.kcal, 0)
                writer.writerow([day.name, date_text(day.day), SLOT_LABELS[slot], meal.clock, meal.text, food_text(meal), kcal])
    writer.writerow([])
    writer.writerow(["Besin ögesi", "Birim", "Haftalık toplam", "Günlük ortalama", "Günlük hedef", "Hedefe göre %"])
    for n in report.nutrients:
        writer.writerow(
            [n.name, n.unit, number(n.total, 2), number(n.daily_average, 2), number(n.target, 2), number(n.percent, 0)]
        )
    return "\ufeff" + out.getvalue()
