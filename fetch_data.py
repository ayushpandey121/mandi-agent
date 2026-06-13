"""
fetch_data.py
─────────────
Smart data fetcher with a 3-tier source strategy:

  Tier 1 (PRIMARY)  — agmarknet.gov.in  (direct scrape, no API key needed,
                       same data, more reliable than the proxy)
  Tier 2 (FALLBACK) — Data.gov.in API   (needs API_KEY in .env,
                       used if Tier 1 fails)
  Tier 3 (CACHE)    — Last successful fetch saved as JSON
  Tier 4 (DEMO)     — Built-in sample data (always works)

Why agmarknet.gov.in first?
  data.gov.in is literally a proxy in front of agmarknet.gov.in.
  Going directly to the source removes one hop and avoids the
  data.gov.in gateway that causes 504 errors.
"""

import json
import logging
import logging.handlers
import os
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from dotenv import load_dotenv
import yaml

load_dotenv()

CACHE_PATH = Path("logs/last_successful_fetch.json")
logger     = logging.getLogger("mandi_agent.fetch")


def load_config(config_path: str = "config.yaml") -> dict:
    with open(config_path) as f:
        return yaml.safe_load(f)


# ══════════════════════════════════════════════════════════════════════════════
# TIER 1 — agmarknet.gov.in direct scraper
# ══════════════════════════════════════════════════════════════════════════════
def _fetch_tier1_agmarknet(config: dict) -> pd.DataFrame:
    """Scrape agmarknet.gov.in directly (no API key needed)."""
    try:
        from fetch_agmarknet import fetch_from_agmarknet
        df = fetch_from_agmarknet(config)
        if not df.empty:
            logger.info("Tier 1 (agmarknet.gov.in): SUCCESS — %d records", len(df))
            return df
        logger.warning("Tier 1 (agmarknet.gov.in): returned empty DataFrame.")
    except Exception as exc:
        logger.error("Tier 1 (agmarknet.gov.in) error: %s", exc)
    return pd.DataFrame()


# ══════════════════════════════════════════════════════════════════════════════
# TIER 2 — Data.gov.in API (with pagination + exponential backoff)
# ══════════════════════════════════════════════════════════════════════════════
def _make_session(total_retries: int = 3) -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=total_retries,
        backoff_factor=1.5,
        status_forcelist=[429, 500, 502, 503],
        allowed_methods=["GET"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _fetch_market_datagov(
    session, base_url, api_key, market_name,
    page_size=100, max_pages=10, max_attempts=4, base_delay=5.0,
) -> list[dict]:
    """Fetch one market from data.gov.in with pagination + backoff."""
    all_records = []
    for page in range(max_pages):
        offset = page * page_size
        params = {
            "api-key": api_key, "format": "json",
            "limit": page_size, "offset": offset,
            "filters[market.keyword]": market_name,
        }
        for attempt in range(1, max_attempts + 1):
            try:
                resp = session.get(base_url, params=params, timeout=(10, 45))
                if resp.status_code == 504:
                    delay = base_delay * (2 ** (attempt - 1))
                    logger.warning("  504 for %s p%d a%d — wait %.0fs",
                                   market_name, page+1, attempt, delay)
                    time.sleep(delay)
                    continue
                resp.raise_for_status()
                records = resp.json().get("records", [])
                if not records:
                    return all_records
                all_records.extend(records)
                if len(records) < page_size:
                    return all_records
                break
            except requests.exceptions.Timeout:
                time.sleep(base_delay * (2 ** (attempt - 1)))
            except Exception as exc:
                logger.error("  Error %s p%d a%d: %s", market_name, page+1, attempt, exc)
                return all_records
        else:
            logger.error("  All attempts failed for %s page %d", market_name, page+1)
            return all_records
    return all_records


def _fetch_tier2_datagov(config: dict) -> pd.DataFrame:
    """Call data.gov.in API with full retry logic."""
    api_key = os.getenv("API_KEY", "")
    if not api_key or api_key == "your_api_gov_in_key_here":
        logger.info("Tier 2 (data.gov.in): skipped — no API key configured.")
        return pd.DataFrame()

    api_cfg  = config["api"]
    session  = _make_session()
    all_rows = []

    for market_cfg in config["markets"]:
        mname = market_cfg["name"]
        logger.info("Tier 2: fetching %s from data.gov.in …", mname)
        recs = _fetch_market_datagov(
            session, api_cfg["base_url"], api_key, mname,
            page_size=api_cfg.get("page_size", 100),
            max_pages=api_cfg.get("max_pages", 10),
            max_attempts=api_cfg.get("max_retry_attempts", 4),
            base_delay=api_cfg.get("retry_base_delay_sec", 5.0),
        )
        for rec in recs:
            unit_p = rec.get("unit_of_price", "Rs./Quintal")
            if "Rs" in unit_p:
                unit_p = "Rs./Quintal"
            all_rows.append({
                "market":      rec.get("market",      mname),
                "state":       rec.get("state",       market_cfg.get("state", "")),
                "commodity":   rec.get("commodity",   ""),
                "arrivals":    _safe_float(rec.get("arrivals", 0.0)),
                "unit_of_arrivals": rec.get("unit_of_arrivals", "Metric Tonnes"),
                "variety":     rec.get("variety",     "Local"),
                "grade":       rec.get("grade",       "Grade A"),
                "min_price":   _safe_float(rec.get("min_price",   0)),
                "max_price":   _safe_float(rec.get("max_price",   0)),
                "modal_price": _safe_float(rec.get("modal_price", 0)),
                "unit_of_price": unit_p,
                "arrival_date":rec.get("arrival_date",""),
            })

    if not all_rows:
        logger.warning("Tier 2 (data.gov.in): no records returned.")
        return pd.DataFrame()

    df = _clean(pd.DataFrame(all_rows))
    logger.info("Tier 2 (data.gov.in): SUCCESS — %d records", len(df))
    return df


# ══════════════════════════════════════════════════════════════════════════════
# TIER 3 — Disk cache
# ══════════════════════════════════════════════════════════════════════════════
def _save_cache(df: pd.DataFrame):
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {"saved_at": datetime.now().isoformat(),
                   "records":  df.to_dict(orient="records")}
        CACHE_PATH.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        logger.info("Cache updated: %s (%d records)", CACHE_PATH, len(df))
    except Exception as exc:
        logger.warning("Could not save cache: %s", exc)


def _load_cache() -> pd.DataFrame:
    if not CACHE_PATH.exists():
        return pd.DataFrame()
    try:
        payload  = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        df       = pd.DataFrame(payload["records"])
        saved_at = payload.get("saved_at", "unknown")
        logger.warning("Tier 3 (cache): using data saved at %s", saved_at)
        return df
    except Exception as exc:
        logger.warning("Could not read cache: %s", exc)
        return pd.DataFrame()


# ══════════════════════════════════════════════════════════════════════════════
# TIER 4 — Sample / demo data
# ══════════════════════════════════════════════════════════════════════════════
def _sample_data(config: dict) -> pd.DataFrame:
    logger.warning("Tier 4 (sample data): all live sources failed.")
    today = datetime.now().strftime("%d/%m/%Y")
    rows  = []
    sample = {
        "Azadpur": [
            ("Tomato",800,1200,1000),("Onion",600,900,750),("Potato",400,650,520),
            ("Cabbage",300,550,420),("Cauliflower",500,900,680),("Brinjal",400,700,550),
            ("Bhindi",600,1000,800),("Carrot",500,800,650),("Spinach",200,400,300),
            ("Garlic",2000,3500,2800),
        ],
        "Okhla": [
            ("Tomato",850,1300,1050),("Onion",620,950,780),("Potato",420,680,540),
            ("Cabbage",280,520,400),("Peas",900,1500,1200),("Ginger",2500,4000,3200),
            ("Lemon",1500,2500,2000),("Capsicum",800,1400,1100),("Methi",300,600,450),
            ("Radish",200,400,300),
        ],
        "Bareilly": [
            ("Wheat",2100,2350,2200),("Paddy",1800,2100,1950),("Maize",1400,1700,1550),
            ("Mustard",4800,5400,5100),("Potato",350,600,480),("Onion",550,850,700),
            ("Tomato",750,1150,950),("Arhar Dal",6000,7500,6800),
            ("Moong Dal",7000,8500,7800),("Sugarcane",300,350,325),
        ],
    }
    for m in config["markets"]:
        for commodity, mn, mx, modal in sample.get(m["name"], []):
            rows.append({
                "market": m["name"], 
                "state": m.get("state",""),
                "commodity": commodity, 
                "arrivals": 10.0,
                "unit_of_arrivals": "Metric Tonnes",
                "variety": "Local",
                "grade": "Grade A",
                "min_price": float(mn), 
                "max_price": float(mx),
                "modal_price": float(modal), 
                "unit_of_price": "Rs./Quintal",
                "arrival_date": today
            })
    return pd.DataFrame(rows)


# ══════════════════════════════════════════════════════════════════════════════
# PUBLIC API
# ══════════════════════════════════════════════════════════════════════════════
def fetch_mandi_data(config: dict) -> pd.DataFrame:
    """
    Fetch with automatic source fallback:
      1. agmarknet.gov.in (direct, no key)
      2. data.gov.in API  (needs API_KEY)
      3. disk cache
      4. built-in sample data
    """
    # Tier 1
    df = _fetch_tier1_agmarknet(config)
    if not df.empty:
        _save_cache(df)
        return df

    # Tier 2
    df = _fetch_tier2_datagov(config)
    if not df.empty:
        _save_cache(df)
        return df

    # Tier 3
    df = _load_cache()
    if not df.empty:
        return df

    # Tier 4
    return _sample_data(config)


# ── Helpers ────────────────────────────────────────────────────────────────────
def _safe_float(value) -> float:
    try:
        return float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return 0.0


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df["commodity"] = df["commodity"].str.strip().str.title()
    df["market"]    = df["market"].str.strip().str.title()
    df = df[df["commodity"] != ""]
    df = df[df["modal_price"] > 0]
    # Deduplicate on commodity, variety, and grade to keep all varieties/grades
    df = df.drop_duplicates(subset=["market", "commodity", "variety", "grade"])
    df = df.sort_values(["market", "commodity", "variety", "grade"]).reset_index(drop=True)
    return df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(levelname)s | %(message)s")
    cfg = load_config()
    df  = fetch_mandi_data(cfg)
    print(df.to_string())