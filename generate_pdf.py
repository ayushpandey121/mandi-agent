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
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from translation_utils import to_bilingual

logger = logging.getLogger("mandi_agent.pdf")

# Register Nirmala UI for Hindi/Devanagari support
try:
    pdfmetrics.registerFont(TTFont('Nirmala', 'C:/Windows/Fonts/Nirmala.ttf'))
    pdfmetrics.registerFont(TTFont('Nirmala-Bold', 'C:/Windows/Fonts/NirmalaB.ttf'))
except Exception as e:
    logger.warning("Could not register Nirmala font for PDF: %s. Falling back to Helvetica.", e)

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
def _build_styles(font_family="Helvetica"):
    bold_font = f"{font_family}-Bold" if font_family != "Nirmala" else "Nirmala-Bold"
    base = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "MandiTitle",
        parent=base["Title"],
        fontSize=22,
        textColor=WHITE,
        alignment=TA_CENTER,
        spaceAfter=4,
        fontName=bold_font,
    )
    subtitle_style = ParagraphStyle(
        "MandiSubtitle",
        parent=base["Normal"],
        fontSize=11,
        textColor=GREEN_LIGHT,
        alignment=TA_CENTER,
        spaceAfter=2,
        fontName=font_family,
    )
    date_style = ParagraphStyle(
        "MandiDate",
        parent=base["Normal"],
        fontSize=10,
        textColor=AMBER,
        alignment=TA_CENTER,
        fontName=bold_font,
    )
    market_header_style = ParagraphStyle(
        "MarketHeader",
        parent=base["Heading1"],
        fontSize=14,
        textColor=WHITE,
        alignment=TA_LEFT,
        spaceBefore=6,
        spaceAfter=4,
        fontName=bold_font,
        leftIndent=6,
    )
    footer_style = ParagraphStyle(
        "MandiFooter",
        parent=base["Normal"],
        fontSize=8,
        textColor=GREY_TEXT,
        alignment=TA_CENTER,
        fontName=font_family,
    )
    return {
        "title":         title_style,
        "subtitle":      subtitle_style,
        "date":          date_style,
        "market_header": market_header_style,
        "footer":        footer_style,
    }


# ── Table helpers ──────────────────────────────────────────────────────────────
def _commodity_table(market_df: pd.DataFrame, font_name="Helvetica", font_bold="Helvetica-Bold", is_hi=False) -> Table:
    """Build the per-market commodity price table with the 9 target columns."""
    style_sheet = getSampleStyleSheet()
    
    hdr_style = ParagraphStyle(
        "PDFTableHeader",
        parent=style_sheet["Normal"],
        fontSize=8,
        textColor=WHITE,
        alignment=TA_CENTER,
        fontName=font_bold
    )
    
    cell_left = ParagraphStyle(
        "PDFCellLeft",
        parent=style_sheet["Normal"],
        fontSize=7.5,
        textColor=GREY_TEXT,
        alignment=TA_LEFT,
        fontName=font_name
    )
    
    cell_center = ParagraphStyle(
        "PDFCellCenter",
        parent=style_sheet["Normal"],
        fontSize=7.5,
        textColor=GREY_TEXT,
        alignment=TA_CENTER,
        fontName=font_name
    )
    
    cell_right = ParagraphStyle(
        "PDFCellRight",
        parent=style_sheet["Normal"],
        fontSize=7.5,
        textColor=GREY_TEXT,
        alignment=TA_RIGHT,
        fontName=font_name
    )

    headers = [
        Paragraph(to_bilingual("Commodity") if is_hi else "Commodity", hdr_style),
        Paragraph(to_bilingual("Arrivals") if is_hi else "Arrivals", hdr_style),
        Paragraph(to_bilingual("Unit of Arrivals") if is_hi else "Unit of Arrivals", hdr_style),
        Paragraph(to_bilingual("Variety") if is_hi else "Variety", hdr_style),
        Paragraph(to_bilingual("Grade") if is_hi else "Grade", hdr_style),
        Paragraph(to_bilingual("Minimum Price") if is_hi else "Minimum Price", hdr_style),
        Paragraph(to_bilingual("Maximum Price") if is_hi else "Maximum Price", hdr_style),
        Paragraph(to_bilingual("Modal Price") if is_hi else "Modal Price", hdr_style),
        Paragraph(to_bilingual("Unit of Price") if is_hi else "Unit of Price", hdr_style),
    ]

    data = [headers]
    for _, row in market_df.iterrows():
        arr = f"{row['arrivals']:,.2f}"
        min_p = f"{row['min_price']:,.2f}"
        max_p = f"{row['max_price']:,.2f}"
        modal_p = f"{row['modal_price']:,.2f}"
        
        data.append([
            Paragraph(str(row["commodity"]), cell_left),
            Paragraph(arr, cell_right),
            Paragraph(str(row["unit_of_arrivals"]), cell_center),
            Paragraph(str(row["variety"]), cell_left),
            Paragraph(str(row["grade"]), cell_center),
            Paragraph(min_p, cell_right),
            Paragraph(max_p, cell_right),
            Paragraph(modal_p, cell_right),
            Paragraph(str(row["unit_of_price"]), cell_center),
        ])

    col_widths = [3.2 * cm, 1.4 * cm, 2.2 * cm, 2.3 * cm, 1.4 * cm, 2.0 * cm, 2.0 * cm, 2.0 * cm, 1.5 * cm]

    # Alternate row shading
    row_styles = []
    for row_idx in range(1, len(data)):
        bg = GREEN_PALE if row_idx % 2 == 0 else WHITE
        row_styles.append(("BACKGROUND", (0, row_idx), (-1, row_idx), bg))

    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        # Header row
        ("BACKGROUND",   (0, 0), (-1, 0), GREEN_DARK),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("BOTTOMPADDING",(0, 0), (-1, 0), 6),
        ("TOPPADDING",   (0, 0), (-1, 0), 6),

        # Data rows
        ("VALIGN",       (0, 1), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 1), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 1), (-1, -1), 4),
        ("LEFTPADDING",  (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),

        # Grid
        ("GRID",         (0, 0), (-1, -1), 0.4, GREY_MID),
        ("LINEBELOW",    (0, 0), (-1, 0),  1.0, GREEN_MID),

        *row_styles,
    ]))
    return table


def _summary_table(df: pd.DataFrame, font_name="Helvetica", font_bold="Helvetica-Bold", is_hi=False) -> Table:
    """Top-of-report summary: total commodities per market."""
    counts = df.groupby("market")["commodity"].count().reset_index()
    counts.columns = ["Market", "Commodities Tracked"]

    lbl_market = to_bilingual("Market") if is_hi else "Market"
    lbl_tracked = to_bilingual("Commodities Tracked") if is_hi else "Commodities Tracked"

    data = [[lbl_market, lbl_tracked]]
    for _, row in counts.iterrows():
        data.append([row["Market"], str(row["Commodities Tracked"])])

    table = Table(data, colWidths=[10 * cm, 6 * cm])
    table.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0),  GREEN_MID),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  WHITE),
        ("FONTNAME",      (0, 0), (-1, 0),  font_bold),
        ("FONTSIZE",      (0, 0), (-1, -1), 10),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("GRID",          (0, 0), (-1, -1), 0.5, GREY_MID),
        ("BACKGROUND",    (0, 1), (-1, -1), GREY_LIGHT),
        ("TOPPADDING",    (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    # Since table cell texts are not Paragraphs in _summary_table, ReportLab's standard Table grid font needs overrides for data rows
    table.setStyle(TableStyle([
        ("FONTNAME",      (0, 1), (-1, -1), font_name),
    ]))
    return table


# ── Header banner drawn on every page ─────────────────────────────────────────
class _HeaderCanvas:
    """Mixin applied via onFirstPage / onLaterPages callbacks."""

    @staticmethod
    def draw_header(canvas, doc, report_title, report_date, is_hi=False):
        canvas.saveState()
        w, h = A4

        font_name = "Nirmala" if is_hi else "Helvetica"
        font_bold = "Nirmala-Bold" if is_hi else "Helvetica-Bold"

        # Green banner
        canvas.setFillColor(GREEN_DARK)
        canvas.rect(0, h - 90, w, 90, fill=1, stroke=0)

        # Title
        canvas.setFillColor(WHITE)
        canvas.setFont(font_bold, 18 if is_hi else 20)
        canvas.drawCentredString(w / 2, h - 38, to_bilingual(report_title) if is_hi else report_title)

        # Subtitle
        canvas.setFillColor(GREEN_LIGHT)
        canvas.setFont(font_name, 10 if is_hi else 11)
        sub = "कृषि बाजार मूल्य — एगमार्कनेट (Agricultural Market Prices — AGMARKNET)" if is_hi else "Agricultural Market Prices — AGMARKNET"
        canvas.drawCentredString(w / 2, h - 56, sub)

        # Date badge
        canvas.setFillColor(AMBER)
        canvas.setFont(font_bold, 9 if is_hi else 10)
        lbl_date = f"रिपोर्ट तिथि: {report_date} (Report Date: {report_date})" if is_hi else f"Report Date: {report_date}"
        canvas.drawCentredString(w / 2, h - 74, lbl_date)

        # Footer
        canvas.setFillColor(GREY_TEXT)
        canvas.setFont(font_name, 7.5 if is_hi else 8)
        now_str = datetime.now().strftime('%d %b %Y, %I:%M %p')
        if is_hi:
            footer_text = (
                f"उत्पन्न: {now_str} (Generated)  |  "
                f"स्रोत: एगमार्कनेट / डेटा.गव.इन (Source: AGMARKNET)  |  "
                f"कीमतें ₹ प्रति क्विंटल में (Prices in ₹ per Quintal)"
            )
        else:
            footer_text = (
                f"Generated on {now_str}  |  "
                f"Source: AGMARKNET / Data.gov.in  |  "
                f"Prices in ₹ per Quintal"
            )
        canvas.drawCentredString(w / 2, 22, footer_text)
        canvas.setStrokeColor(GREEN_MID)
        canvas.line(1.5 * cm, 32, w - 1.5 * cm, 32)

        # Page number
        canvas.setFont(font_name, 8)
        lbl_page = f"पृष्ठ {doc.page} (Page {doc.page})" if is_hi else f"Page {doc.page}"
        canvas.drawRightString(w - 1.5 * cm, 22, lbl_page)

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

    lang = config.get("report", {}).get("language", "en")
    is_hi = (lang == "hi")
    
    font_name = "Nirmala" if is_hi else "Helvetica"
    font_bold = "Nirmala-Bold" if is_hi else "Helvetica-Bold"

    report_title = config.get("report", {}).get("title", "Daily Mandi Rate Report")
    styles = _build_styles(font_family=font_name)

    # ── Page callbacks ─────────────────────────────────────────────────────────
    def on_first_page(canvas, doc):
        _HeaderCanvas.draw_header(canvas, doc, report_title, display_date, is_hi=is_hi)

    def on_later_pages(canvas, doc):
        _HeaderCanvas.draw_header(canvas, doc, report_title, display_date, is_hi=is_hi)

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
    lbl_summary = to_bilingual("Market Summary") if is_hi else "Market Summary"
    story.append(Paragraph(lbl_summary, ParagraphStyle(
        "SectionHead", fontSize=12, textColor=GREEN_DARK,
        fontName=font_bold, spaceAfter=6
    )))
    story.append(_summary_table(df, font_name=font_name, font_bold=font_bold, is_hi=is_hi))
    story.append(Spacer(1, 0.6 * cm))
    story.append(HRFlowable(width="100%", thickness=1, color=GREEN_MID))
    story.append(Spacer(1, 0.4 * cm))

    # ── Per-market sections ────────────────────────────────────────────────────
    unique_markets = df[["market", "state"]].drop_duplicates().values.tolist()

    for market_name, state_name in unique_markets:
        market_df = df[(df["market"] == market_name) & (df["state"] == state_name)]

        if market_df.empty:
            continue

        # ── Market header block ────────────────────────────────────────────────
        # Coloured banner via a 1-row table (Paragraph background colour workaround)
        header_data = [[Paragraph(
            f"🏪  {market_name}  —  {state_name}",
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
        
        lbl_arr = to_bilingual("Arrival Date:") if is_hi else "Arrival Date:"
        lbl_comm = to_bilingual("Commodities:") if is_hi else "Commodities:"
        lbl_unit = to_bilingual("Unit:") if is_hi else "Unit:"
        lbl_curr = "रु. प्रति क्विंटल (₹ per Quintal)" if is_hi else "₹ per Quintal"
        
        meta_text = (
            f"<font color='#757575'>{lbl_arr}</font> <b>{arrival_date}</b>"
            f"  &nbsp;|&nbsp;  "
            f"<font color='#757575'>{lbl_comm}</font> <b>{len(market_df)}</b>"
            f"  &nbsp;|&nbsp;  "
            f"<font color='#757575'>{lbl_unit}</font> <b>{lbl_curr}</b>"
        )
        meta_para = Paragraph(meta_text, ParagraphStyle(
            "Meta", fontSize=9, textColor=GREY_TEXT,
            fontName=font_name, spaceBefore=4, spaceAfter=6
        ))

        block = KeepTogether([
            header_table,
            Spacer(1, 0.2 * cm),
            meta_para,
            _commodity_table(market_df, font_name=font_name, font_bold=font_bold, is_hi=is_hi),
            Spacer(1, 0.6 * cm),
        ])
        story.append(block)

    # ── Disclaimer ─────────────────────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_MID))
    story.append(Spacer(1, 0.2 * cm))
    
    if is_hi:
        disclaimer_text = (
            "अस्वीकरण: कीमतें सांकेतिक हैं और एगमार्कनेट/डेटा.गव.इन से ली गई हैं। "
            "वास्तविक बाजार कीमतें भिन्न हो सकती हैं। सभी कीमतें भारतीय रुपये (₹) प्रति क्विंटल में हैं। "
            "(Disclaimer: Prices are indicative and sourced from AGMARKNET/Data.gov.in. "
            "Actual market prices may vary. All prices are in Indian Rupees (₹) per Quintal.)"
        )
    else:
        disclaimer_text = (
            "Disclaimer: Prices are indicative and sourced from AGMARKNET/Data.gov.in. "
            "Actual market prices may vary. All prices are in Indian Rupees (₹) per Quintal."
        )
        
    story.append(Paragraph(
        disclaimer_text,
        ParagraphStyle("Disclaimer", fontSize=8, textColor=GREY_TEXT,
                       alignment=TA_CENTER, fontName=font_name)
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
