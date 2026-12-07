# PipsGoX Market Scanners

PipsGoX provides Index RS, Stock RS + Technical, VCP, and Company Insights in a compact browser UI. Scanner calculations and data sources remain in the existing Python engines. The web service uses FastAPI and runs long scans as background jobs so the browser does not need to hold a long-running request open.

## Deploy on Render

1. Push this repository to GitHub.
2. In Render, choose **New → Blueprint** and connect the GitHub repository.
3. Render reads `render.yaml`; review the `pipsgox-bv` web service and choose **Apply**.
4. Wait for the first deploy to finish, then open the service URL.

The Blueprint uses a Singapore web service on the Starter plan, installs `requirements.txt`, starts `server:app`, and checks `/api/health`. You can change the service plan or region in `render.yaml` before creating the service. No database or secrets are required for the scanners. Render's in-memory job status and market-data cache reset when the service restarts, so an active scan must be submitted again after a restart.

For local development:

```bash
pip install -r requirements.txt
uvicorn server:app --reload --host 0.0.0.0 --port 8000
```

## Scanners

- **Index RS:** the 28-index universe, NIFTY 50 benchmark, 63 / 126 / 189 / 252 trading-bar relative performance, and Pine-compatible 1–99 ranking.
- **Stock RS + Technical:** full NSE equity universe with optional RS, distance-from-52-week-high, minimum price, Minervini trend, and moving-average filters. Results include the separate F&O list.
- **VCP:** same VCP qualification and filters as the existing scanner, including optional trend, 52-week range, 50DMA, 44SMA, candle, and RS checks.
- **Company Insights:** Screener and NSE company data, historical valuation and growth, shareholders, peers, corporate actions, and one year of deal activity.

Scans run one at a time in the service process. The API returns a job ID immediately and the browser polls for progress state and results. Job records are process-local; they are not a durable history.

## Daily Stock RS Telegram CSV

The GitHub Actions workflow runs the Stock RS EOD scan at 21:00 India time (15:30 UTC), skips weekends and NSE Capital Market trading holidays, and sends the main Stock RS results CSV to Telegram. It excludes the separately displayed F&O results. To enable delivery, add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` as repository Actions secrets. The bot must be able to message the destination. The workflow can also be started manually from GitHub Actions.

The scheduled run checks that NSE reports today's date as its latest trade date. If NSE cannot confirm the date, the job fails without scanning. GitHub Actions schedules can start later than the configured minute during high load.

## Notes

The RS score is an IBD-style approximation, not IBD's proprietary RS Rating. Market data and third-party public sources may be delayed or temporarily unavailable.
