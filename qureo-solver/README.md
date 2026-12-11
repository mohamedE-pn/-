# QUREO Solver server

Railway-hosted QUREO dashboard. Login uses a temporary in-memory HTTP session; passwords are cleared immediately after authentication. The answer bank is fetched from its public source at runtime. A chapter is submitted only when every question ID and answer type matches the bank; missing answers are never guessed.

## Environment
- `PORT` is provided by Railway.
- `ANSWER_BANK_URL` optionally overrides the public answer-bank JSON URL.

## Routes
- `GET /api/health`
- `POST /api/qureo/connect`
- `GET /api/qureo/me`
- `POST /api/qureo/solve`
- `POST /api/qureo/disconnect`
