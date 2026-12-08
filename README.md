# Vantrace scoring API

Scores a payment for fraud and AML and answers within 150 ms. The mock model in `vantrace-mock-scoring-model/` is unchanged.

## Run

```bash
docker compose up --build
```

API on port 8000. Docs at `http://localhost:8000/docs`. OpenAPI at `http://localhost:8000/v1/schema/`. Admin at `http://localhost:8000/admin/`.

On startup the API creates a Django superuser from `.env` when that username does not already exist. Sign in with these values:

```
DJANGO_SUPERUSER_USERNAME=admin
DJANGO_SUPERUSER_EMAIL=admin@localhost
DJANGO_SUPERUSER_PASSWORD=admin
```

A later edit to the password in `.env` leaves an existing user unchanged.

```bash
curl -s -X POST localhost:8000/v1/api-keys -H 'content-type: application/json' -d '{"plan":"starter"}'

curl -s -X POST localhost:8000/v1/transactions \
  -H "authorization: Bearer vt_test_..." \
  -H "idempotency-key: pay-1" \
  -H 'content-type: application/json' \
  -d '{"amount":"250000.00","currency":"NGN","sender_account":"0123456789","receiver_account":"9876543210"}'

curl -s localhost:8000/v1/usage -H "authorization: Bearer vt_test_..."
```

`pytest` from `api/` runs the suite.

## Decisions

The model usually takes longer than 150 ms and fails about 10% of the time, so the request makes one 100 ms attempt. The response is always a decision. `approve` requires a score. If the model does not answer and no rule fired, the decision is `review`. A rule and the model are combined by taking the stricter outcome (`decline` over `review` over `approve`). A blocklisted receiver is `decline` even when the model approves. A later score may update only a review that was caused by the model being unavailable. Repeating the same idempotency key returns that updated row once the score is stored, and returns the first body until then.

The idempotency row is committed before the model call, so a duplicate in flight does not score again. Velocity uses a short Postgres advisory lock around the count and insert only. Plan limits are a fixed one-minute window (60 or 600). Webhooks are HMAC-SHA256 and are written in the same database transaction as the decision.

Assumptions: one API key is one partner; sandbox key creation is unauthenticated and limited by IP; amounts are decimal strings; the ₦5,000,000 rule applies to NGN only; usage is the UTC month and counts a fallback decision once.

## With more time

Authenticated key issuance, more than one key per partner, a sliding-window rate limit, webhook secrets encrypted at rest, and a load test of the 150 ms path.

## Design Idea

Cursor was used to draft this service from a written design. Rejected suggestions: waiting for the model, approving when the model is down, storing money as float, a Redis lock beside the idempotency row, and a general rules language. Rule changes are data. A new kind of rule is a function in `scoring/rules.py`.
