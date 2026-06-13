"""
main.py
Daily Mandi Rate Agent — main orchestrator.

Run once:
    python main.py

Run with scheduling (keeps process alive):
    python main.py --schedule
"""

import argparse
import logging
import logging.handlers
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import schedule
import yaml


# ── Logging setup ──────────────────────────────────────────────────────────────
def setup_logging(config: dict) -> logging.Logger:
    log_cfg = config.get("logging", {})
    log_file = log_cfg.get("file", "logs/mandi_agent.log")
    log_level = getattr(logging, log_cfg.get("level", "INFO").upper(), logging.INFO)
    max_mb = log_cfg.get("max_size_mb", 10)
    backups = log_cfg.get("backup_count", 5)

    Path(log_file).parent.mkdir(parents=True, exist_ok=True)

    root_logger = logging.getLogger("mandi_agent")
    root_logger.setLevel(log_level)

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Rotating file handler
    fh = logging.handlers.RotatingFileHandler(
        log_file,
        maxBytes=max_mb * 1024 * 1024,
        backupCount=backups,
        encoding="utf-8",
    )
    fh.setFormatter(fmt)
    root_logger.addHandler(fh)

    # Console handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    root_logger.addHandler(ch)

    return root_logger


# ── Core workflow ──────────────────────────────────────────────────────────────
def run_pipeline(config: dict) -> dict:
    """
    Execute the full pipeline:
        1. Fetch mandi data
        2. Generate PDF report
        3. Generate PNG images

    Returns:
        dict with keys: 'pdf', 'images', 'success'
    """
    from fetch_data import fetch_mandi_data
    from generate_pdf import generate_pdf
    from generate_images import generate_images

    logger = logging.getLogger("mandi_agent.main")
    result = {"pdf": None, "images": [], "success": False}

    logger.info("=" * 60)
    logger.info("Daily Mandi Rate Agent - Pipeline Started")
    logger.info("Timestamp: %s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    logger.info("=" * 60)

    # 1. Fetch data
    logger.info("Step 1/3 - Fetching mandi data...")
    try:
        df = fetch_mandi_data(config)
        if df.empty:
            logger.error("No data fetched. Aborting pipeline.")
            return result
        logger.info(
            "Data fetched: %d records across %d markets.",
            len(df),
            df["market"].nunique(),
        )

        # Translate DataFrame values to bilingual Hindi (English) format if requested
        lang = config.get("report", {}).get("language", "en")
        if lang == "hi":
            logger.info("Translating report data to bilingual Hindi (English)...")
            from translation_utils import translate_batch
            
            # Only translate commodity, variety, and unit columns.
            # Market names and state names are proper nouns that should NOT be translated.
            cols_to_translate = ["commodity", "variety", "unit_of_arrivals", "unit_of_price"]
            
            # Gather all unique values across target columns to batch translate
            all_unique_vals = set()
            for col in cols_to_translate:
                if col in df.columns:
                    all_unique_vals.update(df[col].dropna().unique())
            
            translated_map = translate_batch(list(all_unique_vals))
            
            # Map columns to bilingual format
            for col in cols_to_translate:
                if col in df.columns:
                    def make_bilingual(val):
                        if not val:
                            return val
                        val_str = str(val).strip()
                        hindi = translated_map.get(val_str, val_str)
                        if hindi.lower() == val_str.lower() or val_str.isdigit():
                            return val_str
                        return f"{hindi} ({val_str})"
                    
                    df[col] = df[col].map(make_bilingual)
    except Exception as exc:
        logger.error("Fatal error during data fetch: %s", exc, exc_info=True)
        return result

    # 2. Generate PDF
    logger.info("Step 2/3 - Generating PDF report...")
    try:
        pdf_dir = os.path.join("reports", "pdf")
        pdf_path = generate_pdf(df, config, output_dir=pdf_dir)
        result["pdf"] = pdf_path
        logger.info("PDF report: %s", pdf_path)
    except Exception as exc:
        logger.error("PDF generation failed: %s", exc, exc_info=True)

    # 3. Generate images
    logger.info("Step 3/3 - Generating PNG images...")
    try:
        img_dir = os.path.join("reports", "images")
        images = generate_images(df, config, output_dir=img_dir)
        result["images"] = images
        for p in images:
            logger.info("Image saved: %s", p)
    except Exception as exc:
        logger.error("Image generation failed: %s", exc, exc_info=True)

    result["success"] = result["pdf"] is not None or len(result["images"]) > 0

    logger.info("=" * 60)
    logger.info(
        "Pipeline complete - PDF: %s | Images: %d",
        "Yes" if result["pdf"] else "No",
        len(result["images"]),
    )
    logger.info("=" * 60)
    return result


# ── Scheduler wrapper ──────────────────────────────────────────────────────────
def scheduled_run(config: dict):
    """Wrapper for scheduled execution with error isolation."""
    logger = logging.getLogger("mandi_agent.scheduler")
    try:
        run_pipeline(config)
    except Exception as exc:
        logger.error("Scheduled run failed: %s", exc, exc_info=True)


# ── CLI ────────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="Daily Mandi Rate Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py                  # Run once immediately
  python main.py --schedule       # Keep running on daily schedule
  python main.py --config my.yaml # Use custom config file
        """,
    )
    parser.add_argument(
        "--schedule", "-s",
        action="store_true",
        help="Run on schedule (defined in config.yaml) instead of once.",
    )
    parser.add_argument(
        "--config", "-c",
        default="config.yaml",
        help="Path to config YAML file (default: config.yaml)",
    )
    args = parser.parse_args()

    # Load config
    config_path = args.config
    if not os.path.exists(config_path):
        print(f"ERROR: Config file not found: {config_path}")
        sys.exit(1)

    with open(config_path) as f:
        config = yaml.safe_load(f)

    # Setup logging
    logger = setup_logging(config)

    if args.schedule:
        cron_time = config.get("schedule", {}).get("cron", "0 8 * * *")
        # Parse hour:minute from cron string  (minute hour ...)
        parts = cron_time.split()
        run_time = f"{int(parts[1]):02d}:{int(parts[0]):02d}"

        logger.info("Scheduler started. Daily run at: %s", run_time)
        schedule.every().day.at(run_time).do(scheduled_run, config=config)

        # Also run immediately on start
        logger.info("Running pipeline immediately on startup ...")
        run_pipeline(config)

        while True:
            schedule.run_pending()
            time.sleep(60)
    else:
        result = run_pipeline(config)
        sys.exit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
