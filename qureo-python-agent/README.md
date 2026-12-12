# QUREO Python Agent

A small Python/Playwright service that keeps a persistent Chromium profile, lets the student sign in directly to the official QUREO portal, inspects the current lesson page, and records progress in SQLite.

## Run locally

```bash
pip install -r requirements.txt
playwright install chromium
uvicorn app:app --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000`. Sign in manually in the portal window/session. The service only navigates within `https://me-portal.qureo.education/`.

## Railway

Mount a persistent volume at `/data`; set `DATA_DIR=/data` and `BROWSER_PROFILE=/data/chromium-profile`. The service needs a persistent volume so the browser session and progress survive restarts.

## Safety and current scope

This initial version does not bypass CloudFront, CAPTCHA, access controls, or portal restrictions. It does not submit answers or change grades. It provides a browser session and page inspection foundation; question understanding/solution suggestions and explicit student-confirmed actions are the next stage. Never put portal passwords or API keys in source control.
