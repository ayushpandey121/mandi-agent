"""
fetch_agmarknet.py
──────────────────
Fetches daily mandi prices DIRECTLY from the official React backend API of
agmarknet.gov.in — no API key or browser automation/CAPTCHAs required.

Methodology:
1. Dynamically retrieve the latest filter configuration (state, market, and district list)
   from the agmarknet.gov.in public filters endpoint.
2. Resolve user-friendly market and state names from `config.yaml` to their official
   numeric IDs using a smart, noise-tolerant substring/token matching algorithm.
3. Construct a single POST query to the `/prices-and-arrivals/market-report/daily` endpoint
   containing all resolved IDs for the target date.
4. Try previous days (up to 3) if no data is found for today.
"""

import logging
import time
import requests
import pandas as pd
from datetime import datetime, timedelta
from typing import Optional, List, Dict

logger = logging.getLogger("mandi_agent.agmarknet_api")

BASE_API_URL = "https://api.agmarknet.gov.in/v1"
FILTERS_URL = f"{BASE_API_URL}/daily-price-arrival/filters"
REPORT_URL = f"{BASE_API_URL}/prices-and-arrivals/market-report/daily"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
}

# ── Fallback Mappings (in case the filters API is temporarily down) ───────────
FALLBACK_STATES = {"delhi": 25, "nct of delhi": 25, "uttar pradesh": 34}
FALLBACK_MARKETS = {
    (25, "azadpur"): 3445,
    (25, "keshopur"): 423,
    (25, "najafgarh"): 48,
    (25, "narela"): 47,
    (25, "shahdara"): 424,
    (25, "gazipur fish"): 1629,
    (25, "gazipur flower"): 1627,
    (25, "gazipur fruit"): 4707,
    (34, "bareilly"): 302,
}

def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    return session

def _get_api_filters(session: requests.Session) -> Dict:
    """Fetch filters/catalogs from the API."""
    try:
        logger.info("Fetching AGMARKNET filters...")
        resp = session.get(FILTERS_URL, timeout=15)
        resp.raise_for_status()
        return resp.json().get("data", {})
    except Exception as exc:
        logger.warning("Failed to fetch dynamic filters from API: %s. Attempting to load from local fallback cache...", exc)
        try:
            import os
            import json
            fallback_path = "fallback_filters.json"
            if os.path.exists(fallback_path):
                with open(fallback_path, "r", encoding="utf-8") as f:
                    logger.info("Successfully loaded fallback filters from local cache.")
                    return json.load(f)
        except Exception as local_exc:
            logger.error("Failed to load local fallback filters: %s", local_exc)
        return {}

def _tokenize(text: str) -> List[str]:
    import re
    return re.findall(r'[a-z0-9]+', text.lower())

def _resolve_market_ids(config: dict, filters: dict) -> List[Dict]:
    """
    Resolve market names and state names from config to state/market IDs
    using the filters metadata. If the API filters are unavailable, fall back
    to a static map.
    """
    state_data = filters.get("state_data", [])
    market_data = filters.get("market_data", [])
    
    resolved = []
    
    for m_cfg in config.get("markets", []):
        cfg_name = m_cfg.get("name", "")
        cfg_state = m_cfg["state"]
        
        cfg_name_str = str(cfg_name).strip() if cfg_name is not None else ""
        is_all_markets = cfg_name_str == "" or cfg_name_str.lower() == "all"
        
        state_id = None
        
        # 1. Resolve State
        if state_data:
            state_clean = (
                cfg_state.lower()
                .replace("nct of", "")
                .replace("chhattisgarh", "chattisgarh")
                .replace("chhatisgarh", "chattisgarh")
                .strip()
            )
            for s in state_data:
                s_name = s["state_name"].lower()
                if state_clean in s_name or s_name in state_clean:
                    state_id = s["state_id"]
                    break
        else:
            state_id = FALLBACK_STATES.get(cfg_state.lower())
            
        if state_id is None:
            logger.error("Could not resolve state ID for state: '%s'", cfg_state)
            continue
            
        # 2. Resolve Market(s)
        if is_all_markets:
            logger.info("Resolving ALL markets for state: '%s' (ID: %d)", cfg_state, state_id)
            if market_data:
                count = 0
                for m in market_data:
                    if m.get("state_id") == state_id:
                        resolved.append({
                            "config_name": m["mkt_name"],
                            "state_id": state_id,
                            "market_id": m["id"]
                        })
                        count += 1
                logger.info("Found %d markets dynamically for state '%s'", count, cfg_state)
            else:
                count = 0
                for (fallback_state_id, fallback_name), fid in FALLBACK_MARKETS.items():
                    if fallback_state_id == state_id:
                        resolved.append({
                            "config_name": fallback_name,
                            "state_id": state_id,
                            "market_id": fid
                        })
                        count += 1
                logger.info("Found %d fallback markets for state '%s'", count, cfg_state)
        else:
            market_id = None
            if market_data:
                name_words = set(_tokenize(cfg_name_str))
                candidates = []
                for m in market_data:
                    if m.get("state_id") == state_id:
                        m_name = m["mkt_name"].lower()
                        m_words = set(_tokenize(m_name))
                        
                        if cfg_name_str.lower() in m_name:
                            candidates.append((100, m["id"], m["mkt_name"]))
                            continue
                            
                        overlap = name_words.intersection(m_words)
                        if overlap:
                            score = (len(overlap) / len(name_words)) * 50
                            candidates.append((score, m["id"], m["mkt_name"]))
                
                if candidates:
                    candidates.sort(key=lambda x: x[0], reverse=True)
                    market_id = candidates[0][1]
                    resolved_name = candidates[0][2]
                    logger.info("Matched config market '%s' -> official market '%s' (ID: %d)", cfg_name_str, resolved_name, market_id)
            else:
                for (fallback_state_id, fallback_name), fid in FALLBACK_MARKETS.items():
                    if fallback_state_id == state_id and cfg_name_str.lower() in fallback_name:
                        market_id = fid
                        logger.info("Matched fallback market '%s' -> ID %d", cfg_name_str, market_id)
                        break
                        
            if market_id is None:
                logger.error("Could not resolve market ID for market: '%s' in state '%s'", cfg_name_str, cfg_state)
                continue
                
            resolved.append({
                "config_name": cfg_name_str,
                "state_id": state_id,
                "market_id": market_id
            })
            
    return resolved

def _parse_api_report(res_json: dict, date_str: str) -> List[dict]:
    """Parse the daily report JSON response into standard records."""
    records = []
    
    for state in res_json.get("states", []):
        s_name = state.get("stateName", "")
        for m in state.get("markets", []):
            m_name = m.get("marketName", "")
            for c in m.get("commodities", []):
                c_name = c.get("commodityName", "")
                for d in c.get("data", []):
                    unit_p = d.get("unitOfPrice", "Rs/Quintal")
                    # Standardize to Rs./Quintal matching the screenshot
                    if "Rs" in unit_p:
                        unit_p = "Rs./Quintal"
                    
                    records.append({
                        "market": m_name,
                        "state": s_name,
                        "commodity": c_name,
                        "arrivals": float(d.get("arrivals", 0.0)),
                        "unit_of_arrivals": d.get("unitOfArrivals", "Metric Tonnes"),
                        "variety": d.get("variety", "Local"),
                        "grade": d.get("grade", "Grade A"),
                        "min_price": float(d.get("minimumPrice", 0.0)),
                        "max_price": float(d.get("maximumPrice", 0.0)),
                        "modal_price": float(d.get("modalPrice", 0.0)),
                        "unit_of_price": unit_p,
                        "arrival_date": date_str,
                    })
                    
    return records

def fetch_from_agmarknet(config: dict) -> pd.DataFrame:
    """
    Fetch mandi prices directly from the agmarknet.gov.in React API.
    Bypasses legacy web automation / CAPTCHAs.
    """
    session = _make_session()
    
    # 1. Fetch filters
    filters = _get_api_filters(session)
    
    # 2. Resolve IDs
    resolved_targets = _resolve_market_ids(config, filters)
    if not resolved_targets:
        logger.error("No markets could be resolved. Aborting API fetch.")
        return pd.DataFrame()
        
    # Group resolved targets by state_id to batch queries by state
    from collections import defaultdict
    state_to_markets = defaultdict(list)
    for target in resolved_targets:
        state_to_markets[target["state_id"]].append(target["market_id"])
        
    CHUNK_SIZE = 30
    batches = []
    for state_id, m_ids in state_to_markets.items():
        unique_m_ids = list(set(m_ids))
        for i in range(0, len(unique_m_ids), CHUNK_SIZE):
            batches.append((state_id, unique_m_ids[i:i + CHUNK_SIZE]))
            
    logger.info("Divided %d markets across %d states into %d query batches to prevent timeouts.", len(resolved_targets), len(state_to_markets), len(batches))
    
    # 3. Request date configuration
    today = datetime.now()
    dates_to_try = [today - timedelta(days=d) for d in range(3)]
    
    all_parsed_records = []
    
    for dt in dates_to_try:
        api_date_str = dt.strftime("%Y-%m-%d")
        display_date_str = dt.strftime("%d-%b-%Y")
        
        for batch_idx, (state_id, chunk_m_ids) in enumerate(batches, start=1):
            logger.info("Posting report request for date %s (batch %d/%d, state ID: %d, %d market IDs)...",
                        api_date_str, batch_idx, len(batches), state_id, len(chunk_m_ids))
            
            payload = {
                "date": api_date_str,
                "marketIds": chunk_m_ids,
                "stateIds": [state_id],
                "includeExcel": False
            }
            
            try:
                resp = session.post(REPORT_URL, json=payload, timeout=30)
                if resp.status_code == 200:
                    res_json = resp.json()
                    if res_json.get("success") or res_json.get("states"):
                        records = _parse_api_report(res_json, display_date_str)
                        if records:
                            all_parsed_records.extend(records)
                            logger.info("Successfully fetched %d records for batch %d", len(records), batch_idx)
                else:
                    logger.warning("API returned status code %d for batch %d on date %s", resp.status_code, batch_idx, api_date_str)
            except Exception as exc:
                logger.error("Failed to fetch report for batch %d on date %s: %s", batch_idx, api_date_str, exc)
                
            time.sleep(0.5) # polite delay between batches to avoid rate limiting
            
        time.sleep(1.0) # polite delay between date trials
        
    if not all_parsed_records:
        logger.error("No mandi data found from AGMARKNET API in the last 3 days.")
        return pd.DataFrame()
        
    df = pd.DataFrame(all_parsed_records)
    # Deduplicate keeping the most recent date if multiple dates returned
    # First convert display_date_str to datetime for sorting
    df["dt_parsed"] = pd.to_datetime(df["arrival_date"], format="%d-%b-%Y")
    df = df.sort_values(by="dt_parsed", ascending=False)
    df = df.drop(columns=["dt_parsed"])
    
    return _clean(df)

def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df["commodity"] = df["commodity"].str.strip().str.title()
    df["market"]    = df["market"].str.strip().str.title()
    df = df[df["commodity"] != ""]
    df = df[df["modal_price"] > 0]
    # Deduplicate based on market, commodity, variety, and grade to avoid losing varieties/grades!
    df = df.drop_duplicates(subset=["market", "commodity", "variety", "grade"])
    df = df.sort_values(["market", "commodity", "variety", "grade"]).reset_index(drop=True)
    return df

if __name__ == "__main__":
    import yaml
    import sys
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    with open("config.yaml") as f:
        cfg = yaml.safe_load(f)
    df = fetch_from_agmarknet(cfg)
    if df.empty:
        print("No data returned.")
    else:
        # Avoid console encoding issues on Windows
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except AttributeError:
            pass
        print(df.to_string())