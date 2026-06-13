import os
import json
import logging
import requests
import sys

logger = logging.getLogger("mandi_agent.translation")

CACHE_FILE = os.path.join("logs", "translation_cache.json")

# Professional agricultural translation overrides
HEADER_MAP = {
    "commodity": "वस्तु",
    "arrivals": "आगमन",
    "unit of arrivals": "आगमन की इकाई",
    "variety": "किस्म",
    "grade": "श्रेणी",
    "minimum price": "न्यूनतम मूल्य",
    "maximum price": "अधिकतम मूल्य",
    "modal price": "औसत मूल्य",
    "unit of price": "मूल्य की इकाई",
    "daily mandi rate report": "दैनिक मंडी दर रिपोर्ट",
    "agricultural market prices": "कृषि बाजार मूल्य",
    "arrival date:": "आगमन तिथि:",
    "commodities:": "वस्तुएं:",
    "unit:": "इकाई:",
    "metric tonnes": "मीट्रिक टन",
    "metric tonne": "मीट्रिक टन",
    "tonnes": "टन",
    "rs./quintal": "रु./क्विंटल",
    "rs / quintal": "रु./क्विंटल",
    "rupee per quintal": "रु./क्विंटल",
    "market summary": "बाजार सारांश",
    "disclaimer: prices are indicative and sourced from agmarknet/data.gov.in.": "अस्वीकरण: कीमतें सांकेतिक हैं और एगमार्कनेट/डेटा.गव.इन से ली गई हैं।",
    # Specific commodity and variety corrections
    "bhindi": "भिंडी",
    "bhindi (ladies finger)": "भिंडी",
    "ladies finger": "भिंडी",
    "coriander(leaves)": "धनिया (पत्ता)",
    "coriander": "धनिया",
    "mint(pudina)": "पुदीना",
    "mint": "पुदीना",
    "gourd": "लौकी",
    "bottle gourd": "लौकी",
    "bitter gourd": "करेला",
    "apple": "सेब",
    "potato": "आलू",
    "onion": "प्याज",
    "tomato": "टमाटर",
    "ginger": "अदरक",
    "garlic": "लहसुन",
    "brinjal": "बैंगन",
    "cabbage": "पत्तागोभी",
    "cauliflower": "फूलगोभी",
    "spinach": "पालक",
    "pumpkin": "कद्दू",
    "guava": "अमरूद",
    "mango": "आम",
    "pomegranate": "अनार",
    "pineapple": "अनानास",
    "watermelon": "तरबूज",
    "lemon": "नींबू",
}

_cache = {}

def load_cache():
    global _cache
    if not _cache:
        # Load pre-defined map first
        _cache.update(HEADER_MAP)
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                    # Convert all keys to lowercase for case-insensitive lookup
                    for k, v in saved.items():
                        _cache[k.lower()] = v
            except Exception as e:
                logger.warning("Failed to load translation cache: %s", e)

def save_cache():
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(_cache, f, ensure_ascii=False, indent=4)
    except Exception as e:
        logger.warning("Failed to save translation cache: %s", e)

def translate_text(text: str) -> str:
    if not text:
        return ""
    
    # Strip whitespace
    clean_text = text.strip()
    if clean_text == "" or clean_text.isdigit():
        return clean_text
        
    load_cache()
    key = clean_text.lower()
    
    if key in _cache:
        return _cache[key]
        
    # Query Google Translate API (free client endpoint)
    url = "https://translate.googleapis.com/translate_a/single"
    params = {
        "client": "gtx",
        "sl": "en",
        "tl": "hi",
        "dt": "t",
        "q": clean_text
    }
    
    try:
        # User-agent header is needed to prevent 403 Forbidden
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        }
        resp = requests.get(url, params=params, headers=headers, timeout=5)
        if resp.status_code == 200:
            res_json = resp.json()
            translated = res_json[0][0][0]
            if translated:
                # Save to cache
                _cache[key] = translated
                save_cache()
                return translated
    except Exception as e:
        logger.debug("Failed to translate '%s': %s", clean_text, e)
        
    return clean_text

def to_bilingual(text: str) -> str:
    if not text:
        return ""
        
    clean_text = text.strip()
    if clean_text == "" or clean_text.isdigit():
        return clean_text
        
    hindi = translate_text(clean_text)
    # If they are identical (e.g. untranslatable or numbers), just return the original text
    if hindi.lower() == clean_text.lower():
        return clean_text
        
    return f"{hindi} ({clean_text})"

def translate_batch(texts: list[str]) -> dict[str, str]:
    """Translate a list of strings to Hindi using a single or batch API request."""
    if not texts:
        return {}
        
    load_cache()
    
    to_translate = []
    result = {}
    
    for t in texts:
        if not t:
            continue
        clean = str(t).strip()
        if clean == "" or clean.isdigit():
            result[clean] = clean
            continue
            
        key = clean.lower()
        if key in _cache:
            result[clean] = _cache[key]
        else:
            to_translate.append(clean)
            
    if not to_translate:
        return result
        
    # Translate in chunks of 100 to stay within character limits
    chunk_size = 100
    for chunk_idx in range(0, len(to_translate), chunk_size):
        chunk = to_translate[chunk_idx : chunk_idx + chunk_size]
        query = "\n".join(chunk)
        
        url = "https://translate.googleapis.com/translate_a/single"
        params = {
            "client": "gtx",
            "sl": "en",
            "tl": "hi",
            "dt": "t",
            "q": query
        }
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        }
        
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                for item in data[0]:
                    if len(item) >= 2 and item[0] and item[1]:
                        src = item[1].strip()
                        trans = item[0].strip()
                        if src and trans:
                            _cache[src.lower()] = trans
                            result[src] = trans
            else:
                logger.warning("Translation request failed with status %d", resp.status_code)
        except Exception as e:
            logger.error("Failed to batch translate: %s", e)
            
    # Fallback to source word for anything that failed to translate
    for clean in to_translate:
        if clean not in result:
            result[clean] = clean
            
    save_cache()
    return result

if __name__ == "__main__":
    # Test script directly
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass
    print("Testing translation:")
    print("Apple ->", to_bilingual("Apple"))
    print("Potato ->", to_bilingual("Potato"))
    print("Metric Tonnes ->", to_bilingual("Metric Tonnes"))
    
    print("\nTesting batch translation:")
    test_words = ["Onion", "Tomato", "Garlic", "Ginger"]
    mapped = translate_batch(test_words)
    for w in test_words:
        print(f"{w} -> {mapped.get(w)} ({w})")
