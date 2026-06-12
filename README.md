# 🌾 Daily Mandi Rate Agent

Automatically fetches daily agricultural market (mandi) prices from the official
**AGMARKNET / Data.gov.in API** and generates a clean PDF report plus
WhatsApp-friendly PNG images for each market.

---

## Project Structure

```
mandi_agent/
├── main.py              # Orchestrator & scheduler
├── fetch_data.py        # API data fetching
├── generate_pdf.py      # PDF report generation
├── generate_images.py   # PNG image generation
├── config.yaml          # Markets & settings (edit freely)
├── .env.example         # Copy to .env and add your API key
├── requirements.txt     # Python dependencies
├── logs/                # Auto-created log files
└── reports/
    ├── pdf/             # PDF reports
    └── images/          # PNG images per market
```

---

## Quick Setup

### 1 — Install dependencies

```bash
pip install -r requirements.txt
```

### 2 — Get a free API key

1. Register at <https://data.gov.in/user/register>
2. Log in and visit <https://data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070>
3. Click **"Get API Key"** (or visit your profile → API keys).

### 3 — Configure credentials

```bash
cp .env.example .env
# Open .env and replace the placeholder with your real key:
# API_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

### 4 — (Optional) Edit markets

Open `config.yaml` and adjust the `markets:` list:

```yaml
markets:
  - name: "Azadpur"
    state: "Delhi"
    district: "Delhi"
  - name: "Okhla"
    state: "Delhi"
    district: "Delhi"
  - name: "Bareilly"
    state: "Uttar Pradesh"
    district: "Bareilly"
```

---

## Running

### Run once (manual)

```bash
python main.py
```

### Run on daily schedule

```bash
python main.py --schedule
```

The schedule is controlled by `config.yaml → schedule.cron`.
Default: every day at **08:00 AM IST**.

### Use a custom config

```bash
python main.py --config /path/to/my_config.yaml
```

---

## Output Files

After a successful run you will find:

```
reports/
├── pdf/
│   └── 2026-06-12_mandi_rates.pdf
└── images/
    ├── azadpur_2026-06-12.png
    ├── okhla_2026-06-12.png
    └── bareilly_2026-06-12.png
```

Logs are written to `logs/mandi_agent.log` (rotating, max 10 MB × 5 backups).

---

## Demo / No API Key

If no valid API key is set the agent automatically uses **built-in sample data**
so you can see the reports and images immediately without registration.

---

## API Details

| Field         | Value |
|---------------|-------|
| Provider      | Data.gov.in / NIC |
| Dataset       | AGMARKNET Daily Commodity Prices |
| Resource ID   | `9ef84268-d588-465a-a308-a864a43d0070` |
| Format        | JSON |
| Authentication| API key (free, register at data.gov.in) |
| Rate limit    | Typically 100 req/day on free tier |

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `API_KEY not set` warning | Copy `.env.example` → `.env` and fill in the key |
| Empty records for a market | Market name spelling must exactly match the API; check `config.yaml` |
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` again |
| Images look garbled | Install DejaVu fonts: `sudo apt install fonts-dejavu-core` |
| Scheduled run not firing | Ensure the process is kept alive and the system clock is correct |

---

## Licence

MIT — free for personal and commercial use.
