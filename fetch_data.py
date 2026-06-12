"""
fetch_data.py
Fetches daily mandi rates from the AGMARKNET / Data.gov.in API.
"""

import os
import logging
import time
import requests
import pandas as pd
from datetime import datetime
from dotenv import load_dotenv
import yaml
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── Bootstrap ──────────────────────────────────────────────────────────────────
load_dotenv()

def get_logger():
    return logging.getLogger("mandi_agent.fetch")


def load_config(config_path: str = "config.yaml") -> dict:
    with open(config_path, "r") as f:
        return yaml.safe_load(f)


def _sanitize_url(url: str) -> str:
    """Remove API key from URL before logging."""
    import re
    return re.sub(r"api-key=[^&]+", "api-key=***", url)


# ── Core Fetcher ───────────────────────────────────────────────────────────────
def _fetch_single_market(market_cfg: dict, api_key: str, api_cfg: dict,
                         retries: int = 3, backoff: float = 2.0) -> tuple:
    logger = get_logger()
    market_name = market_cfg["name"]

    params = {
        "api-key": api_key,
        "format": api_cfg["format"],
        "limit": api_cfg["limit"],
        "offset": api_cfg.get("offset", 0),
    }
    if "district" in market_cfg:
        params["filters[district]"] = market_cfg["district"]
    else:
        params["filters[market]"] = market_name

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    }

    last_error = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(
                api_cfg["base_url"], params=params, headers=headers, timeout=20
            )
            resp.raise_for_status()
            data = resp.json()

            records = data.get("records", [])
            matching_records = [
                rec for rec in records
                if market_name.lower() in rec.get("market", "").lower()
            ]

            if not matching_records:
                logger.warning("No records returned for market: %s", market_name)
                return market_name, [], None

            records_out = [
                {
                    "market":       rec.get("market", market_name),
                    "state":        rec.get("state", market_cfg.get("state", "")),
                    "commodity":    rec.get("commodity", ""),
                    "variety":      rec.get("variety", ""),
                    "min_price":    _safe_float(rec.get("min_price", 0)),
                    "max_price":    _safe_float(rec.get("max_price", 0)),
                    "modal_price":  _safe_float(rec.get("modal_price", 0)),
                    "arrival_date": rec.get("arrival_date", ""),
                }
                for rec in matching_records
            ]

            logger.info("Fetched %d records for %s", len(records_out), market_name)
            return market_name, records_out, None

        except requests.exceptions.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            # Sanitize URL — never log the API key
            safe_url = _sanitize_url(str(exc.request.url) if exc.request else "")
            logger.warning(
                "HTTP %s for %s (attempt %d/%d): %s",
                status, market_name, attempt, retries, safe_url
            )
            last_error = f"HTTP {status}"
            if status not in (429, 500, 502, 503, 504):
                break  # Don't retry on 4xx client errors (except 429)

        except requests.exceptions.ConnectionError as exc:
            logger.warning(
                "Connection error for %s (attempt %d/%d): %s",
                market_name, attempt, retries, exc
            )
            last_error = "ConnectionError"

        except requests.exceptions.Timeout:
            logger.warning(
                "Timeout for %s (attempt %d/%d)", market_name, attempt, retries
            )
            last_error = "Timeout"

        except Exception as exc:  # noqa: BLE001
            logger.error("Unexpected error for %s: %s", market_name, exc)
            return market_name, [], str(exc)

        if attempt < retries:
            sleep_time = backoff * attempt
            logger.info("Retrying %s in %.1fs...", market_name, sleep_time)
            time.sleep(sleep_time)

    logger.error("All %d attempts failed for market: %s (%s)", retries, market_name, last_error)
    return market_name, [], last_error


def fetch_mandi_data(config: dict) -> pd.DataFrame:
    """
    Fetches mandi rates from Data.gov.in for the configured markets.
    Returns a cleaned DataFrame, or a sample DataFrame if no API key / all fail.
    """
    logger = get_logger()
    api_key = os.getenv("API_KEY", "").strip()

    if not api_key :
        logger.warning(
            "API_KEY is missing or is the public demo key. "
            "Register at https://data.gov.in/user/register for a personal key. "
            "Using sample data instead."
        )
        return _generate_sample_data(config)

    api_cfg = config["api"]
    all_records: list[dict] = []
    errors: list[str] = []

    # Lower concurrency to avoid hammering rate limits
    max_workers = min(3, len(config["markets"]))

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_market = {
            executor.submit(_fetch_single_market, m_cfg, api_key, api_cfg): m_cfg
            for m_cfg in config["markets"]
        }
        for future in as_completed(future_to_market):
            mname, records, err = future.result()
            if err or not records:
                errors.append(mname)
            else:
                all_records.extend(records)

    if errors:
        logger.warning(
            "Markets with errors/no data (%d): %s",
            len(errors), ", ".join(errors),
        )

    if not all_records:
        logger.error("No data fetched from any market. Falling back to sample data.")
        return _generate_sample_data(config)

    df = pd.DataFrame(all_records)
    df = _clean_dataframe(df)
    logger.info("Total records after cleaning: %d", len(df))
    return df


# ── Helpers ────────────────────────────────────────────────────────────────────
def _safe_float(value) -> float:
    try:
        return float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return 0.0


def _clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df["commodity"] = df["commodity"].str.strip().str.title()
    df["market"]    = df["market"].str.strip().str.title()
    df = df[df["commodity"] != ""]
    df = df[df["modal_price"] > 0]
    df = df.drop_duplicates(subset=["market", "commodity"])
    df = df.sort_values(["market", "commodity"]).reset_index(drop=True)
    return df


def _generate_sample_data(config: dict) -> pd.DataFrame:
    logger = get_logger()
    logger.info("Generating sample/demo data for all configured markets.")

    today = datetime.now().strftime("%d/%m/%Y")
    rows = []

    sample_commodities = {
        "Azadpur": [
            ("Tomato",      800,  1200, 1000),
            ("Onion",       600,   900,  750),
            ("Potato",      400,   650,  520),
            ("Cabbage",     300,   550,  420),
            ("Cauliflower", 500,   900,  680),
            ("Brinjal",     400,   700,  550),
            ("Bhindi",      600,  1000,  800),
            ("Carrot",      500,   800,  650),
            ("Spinach",     200,   400,  300),
            ("Garlic",     2000,  3500, 2800),
        ],
    }

    default_commodities = [
        ("Wheat",    2100, 2400, 2250),
        ("Paddy",    1800, 2150, 1980),
        ("Tomato",    700, 1100,  900),
        ("Onion",     600,  950,  780),
        ("Potato",    400,  650,  520),
        ("Garlic",   2500, 4000, 3200),
        ("Ginger",   1800, 2800, 2300),
        ("Mustard",  4500, 5200, 4850),
        ("Maize",    1500, 1850, 1680),
    ]

    for market_cfg in config["markets"]:
        mname = market_cfg["name"]
        commodities = sample_commodities.get(mname)
        if not commodities:
            m_hash = sum(ord(c) for c in mname)
            price_shift = (m_hash % 21) - 10
            commodities = []
            for commodity, mn, mx, modal in default_commodities:
                factor = 1.0 + (price_shift / 100.0)
                commodities.append((
                    commodity,
                    round(mn * factor, -1),
                    round(mx * factor, -1),
                    round(modal * factor, -1),
                ))

        for commodity, mn, mx, modal in commodities:
            rows.append({
                "market":       mname,
                "state":        market_cfg.get("state", ""),
                "commodity":    commodity,
                "variety":      "Local",
                "min_price":    float(mn),
                "max_price":    float(mx),
                "modal_price":  float(modal),
                "arrival_date": today,
            })

    df = pd.DataFrame(rows)
    logger.info("Sample data rows: %d", len(df))
    return df


# ── CLI entry-point ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    cfg = load_config()
    df = fetch_mandi_data(cfg)
    print(df.to_string())