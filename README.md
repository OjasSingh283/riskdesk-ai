# RiskDesk AI

A responsive, multi-asset **paper-trading** workspace with a FastAPI backend and React web client. It is designed for learning execution discipline and risk awareness; it does not place live brokerage orders.

## Included

- MySQL-backed username/password accounts with PBKDF2 hashes and signed HTTP-only sessions.
- Duplicate username detection and clear API errors.
- Multi-asset instruments: crypto, equity, forex, and commodity.
- Market and limit orders with spread, slippage, fees, row locks, buying-power checks, cancellation, and background matching.
- Long-only paper positions with close-position actions, average entry price, realized/unrealized P&L, stop loss, and take profit.
- Background stop-loss/take-profit monitoring that creates paper exit orders.
- Binance public trade WebSocket for BTC/ETH with reconnect/backoff and offline fallback. Non-crypto starter prices remain simulated by default because free data licensing varies by provider and instrument.
- Persistent one-minute market candles and account equity snapshots.
- RSI-14, annualized Sharpe using a 4% risk-free rate, drawdown, concentration, portfolio history, trade history, and debrief history.
- Local deterministic Risk Desk that works without a key.
- Optional Gemini structured-output debriefs through Google AI Studio.
- Optional Redis event publishing for multi-worker deployments.
- Responsive React dashboard with live charting, risk controls, order lifecycle, position close, metrics, and feed reconnect status.
- Docker Compose for MySQL, Redis, FastAPI, and React development.
- Alembic configuration and an initial revision.

## Local setup

### Existing MySQL installation

1. Create the database and dedicated user in MySQL:

```sql
CREATE DATABASE IF NOT EXISTS riskdesk CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'riskdesk'@'localhost' IDENTIFIED BY 'your-app-password';
CREATE USER IF NOT EXISTS 'riskdesk'@'127.0.0.1' IDENTIFIED BY 'your-app-password';
GRANT ALL PRIVILEGES ON riskdesk.* TO 'riskdesk'@'localhost';
GRANT ALL PRIVILEGES ON riskdesk.* TO 'riskdesk'@'127.0.0.1';
FLUSH PRIVILEGES;
```

2. Copy `.env.example` to `.env` and set `DB_PASSWORD` and a strong `SESSION_SECRET`.

3. Install dependencies:

```bash
python -m pip install -r requirements.txt
cd frontend && npm install && cd ..
```

4. Run the backend:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

5. In another terminal run the frontend:

```bash
cd frontend
npm run dev
```

Open the exact Vite URL, usually `http://localhost:5173` or `http://localhost:5174` if the first port is busy.

The local boot path creates new tables and upgrades the initial MVP columns without deleting data. For a migration-based deployment:

```bash
alembic upgrade head
```

### Docker Compose

If Docker Desktop is installed, the full local stack can run with:

```bash
docker compose up --build
```

Then open `http://localhost:5173`. Docker Compose now defaults to PostgreSQL and reads credentials from your `.env` file (copy `.env.example` to `.env` and set real local values first); no credentials are hardcoded in `docker-compose.yml`. MySQL remains available under the `mysql` Compose profile.

## Optional Gemini AI

The default `AI_PROVIDER=local` is free and works without an API key. To use Gemini:

1. Open Google AI Studio: https://aistudio.google.com/
2. Create an API key.
3. Open the project file:

```text
.env
```

4. Set:

```env
AI_PROVIDER=gemini
GOOGLE_API_KEY=paste-your-key-here
GOOGLE_AI_MODEL=gemini-2.0-flash
```

5. Restart the backend. Never commit `.env` or paste the key into source code.

If the Gemini request fails, RiskDesk automatically falls back to the local rule-based debrief.

## Optional Redis

Redis is not required for a single local process. To enable the optional event publisher:

```env
REDIS_ENABLED=true
REDIS_URL=redis://127.0.0.1:6379/0
```

Use Docker Compose to run Redis locally, or provide a Redis URL from your chosen host.

## Validation

```bash
python -m pytest -q
python -m compileall -q app migrations tests
cd frontend && npm run build
```

Readiness endpoint:

```text
http://127.0.0.1:8000/api/ready
```

## Scope notes

- This is paper trading only.
- Crypto quotes use Binance public data.
- Equity, forex, and commodity quotes use safe local simulation by default. A production deployment needs a data vendor and license appropriate to the intended use.
- Short selling, leverage, and live brokerage execution are intentionally not enabled by default.
- Gemini is optional; the local Risk Desk remains the no-cost fallback.

## Architecture

```text
React web client ──HTTP/WebSocket──> FastAPI API ──> PostgreSQL (default)
                                          │              or MySQL / SQLite
                                          └──Redis pub/sub──> Worker service
                                                                 │ /health /metrics :9100
C++ analytics engine (cpp/) mirrors the Python risk calculations
```

- **API** (`app/main.py`): auth, orders, positions, market data, risk snapshots.
- **Worker** (`app/worker.py`): separate process subscribing to `riskdesk.orders`
  events on Redis pub/sub, publishing heartbeats, structured JSON logs, and
  Prometheus-style counters at `http://localhost:9100/metrics`
  (`/health` for probes).
- **Database**: set `DATABASE_URL` to `postgresql://...`, `mysql://...`, or
  `sqlite:///...`; async drivers (asyncpg/aiomysql/aiosqlite) are selected
  automatically. Without `DATABASE_URL`, the legacy `DB_*` MySQL settings apply.
  Run migrations with `alembic upgrade head` against the same `DATABASE_URL`.
- **C++ analytics** (`cpp/`): RSI-14, Sharpe, max drawdown, and concentration
  with the same semantics/rounding as `app/services/analytics.py`, plus tests
  and a benchmark:

  ```bash
  cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release
  cmake --build cpp/build
  ctest --test-dir cpp/build --output-on-failure
  python3 scripts/benchmark_analytics.py --binary cpp/build/riskdesk-analytics
  ```

## CI and deployment

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request:
Python tests + compile check, frontend build, C++ build/tests/benchmark smoke
test, Docker image build, and Compose validation.

AWS deployment is **not** configured yet: the workflow contains a manual,
gated placeholder job. The owner must first create/configure an AWS account,
OIDC role, container registry, and service (e.g. ECS or App Runner), then
replace the placeholder step. The Docker image and Compose stack are
deploy-ready; no AWS resources are created by this repository.
