"""
generate_images.py
Generates WhatsApp-friendly PNG image reports for each mandi.
"""

import logging
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("mandi_agent.images")

# ── Colour Palette ─────────────────────────────────────────────────────────────
C_BG           = (255, 255, 255)
C_HEADER_BG    = (27,  94,  32)    # dark green
C_HEADER_FG    = (255, 255, 255)
C_SUBHEADER_BG = (56, 142,  60)    # mid green
C_SUBHEADER_FG = (255, 255, 255)
C_DATE_FG      = (255, 143,   0)   # amber
C_COL_HEAD_BG  = (46, 125,  50)
C_COL_HEAD_FG  = (255, 255, 255)
C_ROW_EVEN_BG  = (232, 245, 233)   # pale green
C_ROW_ODD_BG   = (255, 255, 255)
C_ROW_FG       = (33,  33,  33)
C_DIVIDER      = (165, 214, 167)
C_FOOTER_BG    = (33,  33,  33)
C_FOOTER_FG    = (189, 189, 189)
C_PRICE_FG     = (27,  94,  32)    # prices in dark green
C_BADGE_BG     = (255, 143,   0)
C_BADGE_FG     = (255, 255, 255)


# ── Font loader ────────────────────────────────────────────────────────────────
def _load_fonts():
    """Try to load a nice system font, fall back to PIL default."""
    candidates = [
        # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        # macOS
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf",
        "/Library/Fonts/Arial.ttf",
        # Windows
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]

    bold_font = reg_font = None
    for path in candidates:
        if os.path.exists(path):
            try:
                if "Bold" in path or "bold" in path or "bd" in path:
                    if bold_font is None:
                        bold_font = path
                else:
                    if reg_font is None:
                        reg_font = path
            except Exception:
                pass

    def load(path, size):
        if path:
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
        return ImageFont.load_default()

    return {
        "title":      load(bold_font, 26),
        "subtitle":   load(reg_font,  16),
        "date":       load(bold_font, 18),
        "col_header": load(bold_font, 15),
        "row":        load(reg_font,  14),
        "row_bold":   load(bold_font, 14),
        "footer":     load(reg_font,  12),
        "badge":      load(bold_font, 13),
        "market":     load(bold_font, 20),
    }


# ── Drawing primitives ─────────────────────────────────────────────────────────
def _rounded_rect(draw: ImageDraw.ImageDraw, xy, radius: int, fill, outline=None):
    """Draw a rounded rectangle (compatible with all Pillow versions)."""
    x0, y0, x1, y1 = xy
    draw.rectangle([x0 + radius, y0, x1 - radius, y1], fill=fill)
    draw.rectangle([x0, y0 + radius, x1, y1 - radius], fill=fill)
    draw.ellipse([x0, y0, x0 + 2 * radius, y0 + 2 * radius], fill=fill)
    draw.ellipse([x1 - 2 * radius, y0, x1, y0 + 2 * radius], fill=fill)
    draw.ellipse([x0, y1 - 2 * radius, x0 + 2 * radius, y1], fill=fill)
    draw.ellipse([x1 - 2 * radius, y1 - 2 * radius, x1, y1], fill=fill)
    if outline:
        draw.rectangle([x0 + radius, y0, x1 - radius, y0 + 1], fill=outline)
        draw.rectangle([x0 + radius, y1 - 1, x1 - radius, y1], fill=outline)
        draw.rectangle([x0, y0 + radius, x0 + 1, y1 - radius], fill=outline)
        draw.rectangle([x1 - 1, y0 + radius, x1, y1 - radius], fill=outline)


def _text_w(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    try:
        return draw.textlength(text, font=font)
    except AttributeError:
        return draw.textsize(text, font=font)[0]


# ── Image generator ────────────────────────────────────────────────────────────
def _generate_market_image(
    market_name: str,
    state: str,
    market_df: pd.DataFrame,
    report_date: str,
    display_date: str,
    img_cfg: dict,
) -> Image.Image:
    """Create a single-market WhatsApp-ready image."""

    fonts = _load_fonts()

    IMG_W       = img_cfg.get("image_width", 800)
    ROW_H       = img_cfg.get("image_height_per_row", 38)
    HEADER_H    = img_cfg.get("image_header_height", 200)
    PADDING     = 24
    FOOTER_H    = 48
    COL_HEADER_H = 40

    n_rows   = len(market_df)
    table_h  = COL_HEADER_H + n_rows * ROW_H + 10
    total_h  = HEADER_H + table_h + FOOTER_H + PADDING

    img  = Image.new("RGB", (IMG_W, total_h), C_BG)
    draw = ImageDraw.Draw(img)

    # ── Header ─────────────────────────────────────────────────────────────────
    draw.rectangle([0, 0, IMG_W, HEADER_H], fill=C_HEADER_BG)

    # Decorative leaf circles
    for cx, cy, r, alpha in [(60, 30, 50, 40), (IMG_W - 40, 20, 60, 30)]:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*C_SUBHEADER_BG, alpha))
        img.paste(overlay, mask=overlay.split()[3])
        draw = ImageDraw.Draw(img)

    # Title line
    title = img_cfg.get("title", "Daily Mandi Rate Report").upper()
    tw = _text_w(draw, title, fonts["title"])
    draw.text(((IMG_W - tw) // 2, 22), title, font=fonts["title"], fill=C_HEADER_FG)

    # Subtitle
    sub = img_cfg.get("subtitle", "Agricultural Market Prices - AGMARKNET")
    sw = _text_w(draw, sub, fonts["subtitle"])
    draw.text(((IMG_W - sw) // 2, 58), sub, font=fonts["subtitle"], fill=(165, 214, 167))

    # Date badge
    date_text = display_date
    dtw = _text_w(draw, date_text, fonts["date"])
    bx0 = (IMG_W - dtw) // 2 - 14
    bx1 = (IMG_W + dtw) // 2 + 14
    _rounded_rect(draw, [bx0, 88, bx1, 116], 10, C_BADGE_BG)
    draw.text(((IMG_W - dtw) // 2, 90), date_text, font=fonts["date"], fill=C_BADGE_FG)

    # Market name strip
    draw.rectangle([0, HEADER_H - 58, IMG_W, HEADER_H], fill=C_SUBHEADER_BG)
    mkt_text = f"{market_name} | {state}"
    mtw = _text_w(draw, mkt_text, fonts["market"])
    draw.text(((IMG_W - mtw) // 2, HEADER_H - 44), mkt_text,
              font=fonts["market"], fill=C_HEADER_FG)

    # Commodities count badge
    count_text = f"{n_rows} commodities"
    ctw = _text_w(draw, count_text, fonts["badge"])
    draw.text((IMG_W - ctw - PADDING, HEADER_H - 20), count_text,
              font=fonts["badge"], fill=(165, 214, 167))

    # ── Column headers ──────────────────────────────────────────────────────────
    y = HEADER_H + 6
    draw.rectangle([PADDING, y, IMG_W - PADDING, y + COL_HEADER_H], fill=C_COL_HEAD_BG)

    usable_w = IMG_W - 2 * PADDING
    col_widths = [int(usable_w * p) for p in [0.05, 0.38, 0.19, 0.19, 0.19]]
    col_headers = ["#", "Commodity", "Min (₹)", "Max (₹)", "Modal (₹)"]
    col_aligns  = ["center", "left", "right", "right", "right"]

    x = PADDING
    for i, (ch, cw, align) in enumerate(zip(col_headers, col_widths, col_aligns)):
        chw = _text_w(draw, ch, fonts["col_header"])
        if align == "center":
            tx = x + (cw - chw) // 2
        elif align == "right":
            tx = x + cw - chw - 8
        else:
            tx = x + 8
        draw.text((tx, y + (COL_HEADER_H - 15) // 2), ch,
                  font=fonts["col_header"], fill=C_COL_HEAD_FG)
        x += cw

    # ── Data rows ───────────────────────────────────────────────────────────────
    y = HEADER_H + 6 + COL_HEADER_H
    for idx, (_, row) in enumerate(market_df.iterrows()):
        bg = C_ROW_EVEN_BG if idx % 2 == 0 else C_ROW_ODD_BG
        draw.rectangle([PADDING, y, IMG_W - PADDING, y + ROW_H], fill=bg)

        # Subtle left accent bar
        draw.rectangle([PADDING, y, PADDING + 3, y + ROW_H], fill=C_SUBHEADER_BG)

        # Divider
        draw.line([PADDING, y + ROW_H - 1, IMG_W - PADDING, y + ROW_H - 1],
                  fill=C_DIVIDER, width=1)

        cells = [
            str(idx + 1),
            row["commodity"],
            f"₹{row['min_price']:,.0f}",
            f"₹{row['max_price']:,.0f}",
            f"₹{row['modal_price']:,.0f}",
        ]
        cell_fonts  = [fonts["row"], fonts["row_bold"], fonts["row"],
                       fonts["row"], fonts["row_bold"]]
        cell_colors = [C_ROW_FG, C_ROW_FG, C_ROW_FG, C_ROW_FG, C_PRICE_FG]

        x = PADDING
        ty = y + (ROW_H - 14) // 2
        for ci, (cell, cw, align, cf, cc) in enumerate(
            zip(cells, col_widths, col_aligns, cell_fonts, cell_colors)
        ):
            tw2 = _text_w(draw, cell, cf)
            if align == "center":
                tx = x + (cw - tw2) // 2
            elif align == "right":
                tx = x + cw - tw2 - 8
            else:
                tx = x + 12
            draw.text((tx, ty), cell, font=cf, fill=cc)
            x += cw

        y += ROW_H

    # ── Footer ──────────────────────────────────────────────────────────────────
    footer_y = total_h - FOOTER_H
    draw.rectangle([0, footer_y, IMG_W, total_h], fill=C_FOOTER_BG)
    footer_text = (
        f"Source: AGMARKNET / Data.gov.in  •  "
        f"Generated: {datetime.now().strftime('%d %b %Y %I:%M %p')}  •  "
        "Prices in ₹/Quintal"
    )
    ftw = _text_w(draw, footer_text, fonts["footer"])
    draw.text(((IMG_W - ftw) // 2, footer_y + 16), footer_text,
              font=fonts["footer"], fill=C_FOOTER_FG)

    return img


# ── Public API ─────────────────────────────────────────────────────────────────
def generate_images(
    df: pd.DataFrame,
    config: dict,
    output_dir: str = "reports/images",
) -> list[str]:
    """
    Generate one PNG image per market.

    Args:
        df:         DataFrame from fetch_data.fetch_mandi_data()
        config:     Loaded config dict
        output_dir: Directory to save images

    Returns:
        List of absolute paths to generated image files.
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    report_date  = datetime.now().strftime("%Y-%m-%d")
    display_date = datetime.now().strftime("%d %B %Y")
    img_cfg      = config.get("report", {})
    generated    = []

    for market_cfg in config["markets"]:
        market_name = market_cfg["name"]

        mask = df["market"].str.lower().str.contains(market_name.lower(), regex=False)
        market_df = df[mask].reset_index(drop=True)

        if market_df.empty:
            logger.warning(
                "No data for market '%s' - skipping image.", market_name
            )
            continue

        try:
            img = _generate_market_image(
                market_name=market_name,
                state=market_cfg.get("state", ""),
                market_df=market_df,
                report_date=report_date,
                display_date=display_date,
                img_cfg=img_cfg,
            )

            slug     = market_name.lower().replace(" ", "_")
            filename = f"{slug}_{report_date}.png"
            filepath = os.path.join(output_dir, filename)
            img.save(filepath, "PNG", optimize=True)
            generated.append(filepath)
            logger.info("Image saved: %s", filepath)

        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Failed to generate image for %s: %s", market_name, exc
            )

    return generated


# ── CLI entry-point ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import yaml
    from fetch_data import fetch_mandi_data, load_config

    logging.basicConfig(level=logging.INFO)
    cfg  = load_config()
    data = fetch_mandi_data(cfg)
    paths = generate_images(data, cfg)
    for p in paths:
        print(f"Image generated: {p}")
