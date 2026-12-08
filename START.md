# Start the application

Docker Compose starts the API, the worker, Postgres, Redis, and the mock scoring model. The mock model in `vantrace-mock-scoring-model/` is left unchanged.

## Requirements

- Docker Desktop running
- This repo, with a `.env` file at the repo root

`.env` is gitignored. Compose reads it for shared settings. Inside the containers, the database, Redis, and model hosts stay the Compose service names (`db`, `redis`, `scoring-model`). The `DATABASE_URL` in `.env` is for commands you run on the host, such as tests.

```
DJANGO_SECRET_KEY=dev-only-change-me
DJANGO_DEBUG=0
ALLOWED_HOSTS=*

POSTGRES_USER=vantrace
POSTGRES_PASSWORD=vantrace
POSTGRES_DB=vantrace

DATABASE_URL=postgres://vantrace:vantrace@127.0.0.1:5435/vantrace
REDIS_URL=redis://127.0.0.1:6379/0
SCORING_MODEL_URL=http://127.0.0.1:8001

MODEL_SYNC_TIMEOUT_SECONDS=0.1
MODEL_WORKER_TIMEOUT_SECONDS=5
IDEMPOTENCY_LOCK_SECONDS=30
SANDBOX_KEYS_PER_MINUTE=10

LOG_DIR=api/logs

DJANGO_SUPERUSER_USERNAME=admin
DJANGO_SUPERUSER_EMAIL=admin@localhost
DJANGO_SUPERUSER_PASSWORD=admin
```

Postgres is published on host port **5435**. Port 5432 is often already taken by a local Postgres install. Redis and the mock model are not published on the host. The API reaches the model at `http://scoring-model:8001`.

## Start

From the repo root:

```bash
docker compose up --build
```

That builds and starts five services:

| Service | Role |
|---|---|
| `db` | Postgres 16, host port 5435 |
| `redis` | Rate limits |
| `scoring-model` | Unchanged mock model |
| `api` | HTTP API on host port 8000. Runs migrations, then gunicorn |
| `worker` | Retries a score that missed the request budget, and delivers webhooks |

Wait until `api` is healthy. A code change is copied into the image at build time, so rebuild after editing the API:

```bash
docker compose up -d --build api worker
```

Stop the stack with `Ctrl-C`, or `docker compose down` from another terminal.

## Check that it is up

- Admin: [http://localhost:8000/admin/](http://localhost:8000/admin/). On startup the API creates this user from `.env` when the username is missing. Sign in as `admin` / `admin`.
- Health: [http://localhost:8000/health](http://localhost:8000/health)
- Swagger: [http://localhost:8000/docs/](http://localhost:8000/docs/)
- OpenAPI: [http://localhost:8000/v1/schema/](http://localhost:8000/v1/schema/)

Every JSON body is `{ "message", "response_code", "data" }`. `1000` means the request completed. `1001` means a resource was created.

## First requests

Create a sandbox key. No authentication header. `starter` allows 60 scoring requests per minute. `growth` allows 600. Sandbox key creation itself is limited to 10 per minute per IP.

```bash
curl -s -X POST localhost:8000/v1/api-keys \
  -H 'content-type: application/json' \
  -d '{"plan":"starter"}'
```

The raw key is in `data.api_key` and is shown only on this response. An optional `webhook_url` can be sent in the same body. The response also includes `data.webhook_secret`.

Score a payment. `Idempotency-Key` is required. `amount` must be a JSON string with at most two decimal places.

```bash
curl -s -X POST localhost:8000/v1/transactions \
  -H "authorization: Bearer vt_test_..." \
  -H "idempotency-key: pay-1" \
  -H 'content-type: application/json' \
  -d '{"amount":"250000.00","currency":"NGN","sender_account":"0123456789","receiver_account":"9876543210"}'
```

The first call returns HTTP 201. The same key and the same body return HTTP 200 and do not score a second payment. The same key with a different body returns HTTP 409.

The request waits 100 ms for the model. The mock model is usually slower than that, so the first body often has `model_status` `unavailable` and `risk_score` null. The worker then scores the row with a 5 second timeout. Fetch the transaction to see that score:

```bash
curl -s localhost:8000/v1/transactions/<transaction-id> \
  -H "authorization: Bearer vt_test_..."
```

Sending the same `Idempotency-Key` again, after the worker has stored a score, returns that updated row. A repeat that arrives before the worker finishes still returns the first body.

Other calls that use the same bearer token:

```bash
curl -s localhost:8000/v1/transactions -H "authorization: Bearer vt_test_..."
curl -s localhost:8000/v1/usage -H "authorization: Bearer vt_test_..."
curl -s localhost:8000/v1/rules -H "authorization: Bearer vt_test_..."
```

## Tests

Tests use the Postgres URL in `.env` (`127.0.0.1:5435`), so the Compose database must be up. Redis on the host at `6379` is used for the sandbox key-creation limit.

```bash
cd api
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q
```

Run pytest from `api/`. `pytest.ini` lives there.
