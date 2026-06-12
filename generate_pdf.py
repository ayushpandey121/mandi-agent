"""
generate_pdf.py
Generates a formatted PDF report of daily mandi rates using ReportLab.
"""

import logging
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
    KeepTogether,
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

logger = logging.getLogger("mandi_agent.pdf")

# ── Colour palette ─────────────────────────────────────────────────────────────
GREEN_DARK   = colors.HexColor("#1B5E20")
GREEN_MID    = colors.HexColor("#388E3C")
GREEN_LIGHT  = colors.HexColor("#A5D6A7")
GREEN_PALE   = colors.HexColor("#E8F5E9")
AMBER        = colors.HexColor("#FF8F00")
WHITE        = colors.white
GREY_TEXT    = colors.HexColor("#424242")
GREY_LIGHT   = colors.HexColor("#F5F5F5")
GREY_MID     = colors.HexColor("#BDBDBD")


# ── Styles ─────────────────────────────────────────────────────────────────────
def _build_styles():
    base = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "MandiTitle",
        parent=base["Title"],
        fontSize=22,
        textColor=WHITE,
        alignment=TA_CENTER,
        spaceAfter=4,
        fontName="Helvetica-Bold",
    )
    subtitle_style = ParagraphStyle(
        "MandiSubtitle",
        parent=base["Normal"],
        fontSize=11,
        textColor=GREEN_LIGHT,
        alignment=TA_CENTER,
        spaceAfter=2,
        fontName="Helvetica",
    )
    date_style = ParagraphStyle(
        "MandiDate",
        parent=base["Normal"],
        fontSize=10,
        textColor=AMBER,
        alignment=TA_CENTER,
        fontName="Helvetica-Bold",
    )
    market_header_style = ParagraphStyle(
        "MarketHeader",
        parent=base["Heading1"],
        fontSize=14,
        textColor=WHITE,
        alignment=TA_LEFT,
        spaceBefore=6,
        spaceAfter=4,
        fontName="Helvetica-Bold",
        leftIndent=6,
    )
    footer_style = ParagraphStyle(
        "MandiFooter",
        parent=base["Normal"],
        fontSize=8,
        textColor=GREY_TEXT,
        alignment=TA_CENTER,
    )
    return {
        "title":         title_style,
        "subtitle":      subtitle_style,
        "date":          date_style,
        "market_header": market_header_style,
        "footer":        footer_style,
    }


# ── Table helpers ──────────────────────────────────────────────────────────────
def _commodity_table(market_df: pd.DataFrame) -> Table:
    """Build the per-market commodity price table."""
    headers = ["#", "Commodity", "Min Price (₹)", "Max Price (₹)", "Modal Price (₹)"]

    data = [headers]
    for i, (_, row) in enumerate(market_df.iterrows(), start=1):
        data.append([
            str(i),
            row["commodity"],
            f"₹ {row['min_price']:,.0f}",
            f"₹ {row['max_price']:,.0f}",
            f"₹ {row['modal_price']:,.0f}",
        ])

    col_widths = [1.2 * cm, 6.5 * cm, 3.5 * cm, 3.5 * cm, 3.5 * cm]

    # Alternate row shading
    row_styles = []
    for row_idx in range(1, len(data)):
        bg = GREEN_PALE if row_idx % 2 == 0 else WHITE
        row_styles.append(("BACKGROUND", (0, row_idx), (-1, row_idx), bg))

    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        # Header row
        ("BACKGROUND",   (0, 0), (-1, 0), GREEN_DARK),
        ("TEXTCOLOR",    (0, 0), (-1, 0), WHITE),
        ("FONTNAME",     (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, 0), 10),
        ("ALIGN",        (0, 0), (-1, 0), "CENTER"),
        ("BOTTOMPADDING",(0, 0), (-1, 0), 8),
        ("TOPPADDING",   (0, 0), (-1, 0), 8),

        # Data rows
        ("FONTNAME",     (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE",     (0, 1), (-1, -1), 9),
        ("ALIGN",        (0, 1), (0, -1),  "CENTER"),   # row number
        ("ALIGN",        (1, 1), (1, -1),  "LEFT"),     # commodity
        ("ALIGN",        (2, 1), (-1, -1), "RIGHT"),    # prices
        ("TOPPADDING",   (0, 1), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 1), (-1, -1), 5),
        ("LEFTPADDING",  (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),

        # Grid
        ("GRID",         (0, 0), (-1, -1), 0.4, GREY_MID),
        ("LINEBELOW",    (0, 0), (-1, 0),  1.0, GREEN_MID),

        *row_styles,
    ]))
    return table


def _summary_table(df: pd.DataFrame) -> Table:
    """Top-of-report summary: total commodities per market."""
    counts = df.groupby("market")["commodity"].count().reset_index()
    counts.columns = ["Market", "Commodities Tracked"]

    data = [["Market", "Commodities Tracked"]]
    for _, row in counts.iterrows():
        data.append([row["Market"], str(row["Commodities Tracked"])])

    table = Table(data, colWidths=[10 * cm, 6 * cm])
    table.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0),  GREEN_MID),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  WHITE),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 10),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("GRID",          (0, 0), (-1, -1), 0.5, GREY_MID),
        ("BACKGROUND",    (0, 1), (-1, -1), GREY_LIGHT),
        ("TOPPADDING",    (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return table


# ── Header banner drawn on every page ─────────────────────────────────────────
class _HeaderCanvas:
    """Mixin applied via onFirstPage / onLaterPages callbacks."""

    @staticmethod
    def draw_header(canvas, doc, report_title, report_date):
        canvas.saveState()
        w, h = A4

        # Green banner
        canvas.setFillColor(GREEN_DARK)
        canvas.rect(0, h - 90, w, 90, fill=1, stroke=0)

        # Title
        canvas.setFillColor(WHITE)
        canvas.setFont("Helvetica-Bold", 20)
        canvas.drawCentredString(w / 2, h - 38, report_title)

        # Subtitle
        canvas.setFont("Helvetica", 11)
        canvas.setFillColor(GREEN_LIGHT)
        canvas.drawCentredString(w / 2, h - 56, "Agricultural Market Prices — AGMARKNET")

        # Date badge
        canvas.setFillColor(AMBER)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawCentredString(w / 2, h - 74, f"Report Date: {report_date}")

        # Footer
        canvas.setFillColor(GREY_TEXT)
        canvas.setFont("Helvetica", 8)
        canvas.drawCentredString(
            w / 2, 22,
            f"Generated on {datetime.now().strftime('%d %b %Y, %I:%M %p')}  |  "
            "Source: AGMARKNET / Data.gov.in  |  Prices in ₹ per Quintal"
        )
        canvas.setStrokeColor(GREEN_MID)
        canvas.line(1.5 * cm, 32, w - 1.5 * cm, 32)

        # Page number
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 1.5 * cm, 22, f"Page {doc.page}")

        canvas.restoreState()


# ── Public API ─────────────────────────────────────────────────────────────────
def generate_pdf(df: pd.DataFrame, config: dict, output_dir: str = "reports/pdf") -> str:
    """
    Generate a PDF report for all markets.

    Args:
        df:         DataFrame from fetch_data.fetch_mandi_data()
        config:     Loaded config dict
        output_dir: Directory to save the PDF

    Returns:
        Absolute path of the generated PDF file.
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    report_date = datetime.now().strftime("%Y-%m-%d")
    display_date = datetime.now().strftime("%d %B %Y")
    filename = f"{report_date}_mandi_rates.pdf"
    filepath = os.path.join(output_dir, filename)

    report_title = config.get("report", {}).get("title", "Daily Mandi Rate Report")
    styles = _build_styles()

    # ── Page callbacks ─────────────────────────────────────────────────────────
    def on_first_page(canvas, doc):
        _HeaderCanvas.draw_header(canvas, doc, report_title, display_date)

    def on_later_pages(canvas, doc):
        _HeaderCanvas.draw_header(canvas, doc, report_title, display_date)

    # ── Document ───────────────────────────────────────────────────────────────
    doc = SimpleDocTemplate(
        filepath,
        pagesize=A4,
        topMargin=105,
        bottomMargin=45,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
    )

    story = []

    # ── Introductory summary ───────────────────────────────────────────────────
    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("Market Summary", ParagraphStyle(
        "SectionHead", fontSize=12, textColor=GREEN_DARK,
        fontName="Helvetica-Bold", spaceAfter=6
    )))
    story.append(_summary_table(df))
    story.append(Spacer(1, 0.6 * cm))
    story.append(HRFlowable(width="100%", thickness=1, color=GREEN_MID))
    story.append(Spacer(1, 0.4 * cm))

    # ── Per-market sections ────────────────────────────────────────────────────
    markets_in_data = df["market"].unique()

    for market_cfg in config["markets"]:
        market_name = market_cfg["name"]

        # Find matching data (case-insensitive substring match)
        mask = df["market"].str.lower().str.contains(market_name.lower(), regex=False)
        market_df = df[mask]

        if market_df.empty:
            logger.warning("No data for market '%s' - skipping in PDF.", market_name)
            continue

        # ── Market header block ────────────────────────────────────────────────
        # Coloured banner via a 1-row table (Paragraph background colour workaround)
        header_data = [[Paragraph(
            f"🏪  {market_name}  —  {market_cfg.get('state', '')}",
            styles["market_header"]
        )]]
        header_table = Table(header_data, colWidths=["100%"])
        header_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), GREEN_MID),
            ("TOPPADDING",    (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING",   (0, 0), (-1, -1), 8),
        ]))

        # Metadata line
        arrival_date = market_df["arrival_date"].iloc[0] if "arrival_date" in market_df.columns else display_date
        meta_text = (
            f"<font color='#757575'>Arrival Date:</font> <b>{arrival_date}</b>"
            f"  &nbsp;|&nbsp;  "
            f"<font color='#757575'>Commodities:</font> <b>{len(market_df)}</b>"
            f"  &nbsp;|&nbsp;  "
            f"<font color='#757575'>Unit:</font> <b>₹ per Quintal</b>"
        )
        meta_para = Paragraph(meta_text, ParagraphStyle(
            "Meta", fontSize=9, textColor=GREY_TEXT,
            fontName="Helvetica", spaceBefore=4, spaceAfter=6
        ))

        block = KeepTogether([
            header_table,
            Spacer(1, 0.2 * cm),
            meta_para,
            _commodity_table(market_df),
            Spacer(1, 0.6 * cm),
        ])
        story.append(block)

    # ── Disclaimer ─────────────────────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_MID))
    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph(
        "Disclaimer: Prices are indicative and sourced from AGMARKNET/Data.gov.in. "
        "Actual market prices may vary. All prices are in Indian Rupees (₹) per Quintal.",
        ParagraphStyle("Disclaimer", fontSize=8, textColor=GREY_TEXT,
                       alignment=TA_CENTER, fontName="Helvetica-Oblique")
    ))

    doc.build(story, onFirstPage=on_first_page, onLaterPages=on_later_pages)
    logger.info("PDF report saved: %s", filepath)
    return filepath


# ── CLI entry-point ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import yaml
    from fetch_data import fetch_mandi_data, load_config

    logging.basicConfig(level=logging.INFO)
    cfg = load_config()
    data = fetch_mandi_data(cfg)
    path = generate_pdf(data, cfg)
    print(f"PDF generated: {path}")
