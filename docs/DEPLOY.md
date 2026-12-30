# Deploying Project X

One container image runs everything. The same image starts as:

| Process | Command | Scale |
|---|---|---|
| API + cockpit | `projectx api --host 0.0.0.0 --port 8010` | horizontally, behind a load balancer |
| Worker + scheduler | `projectx worker` | 1 or more (the scheduler elects one leader through Postgres) |
| Migrations | `projectx migrate` | once per release, before the new API starts |

Stateful dependencies: **PostgreSQL 18 with pgvector**, **S3-compatible object storage** (once you run more than one
server), and an **SMTP provider**. There is no Redis: jobs, locks and caches live in Postgres.

## 1. Try it locally

```bash
docker compose up --build        # http://localhost:8010   ·  mail catcher on http://localhost:8025
docker compose run --rm api projectx seed-demo   # optional practice company
```

## 2. Before the first production deploy

1. **Generate secrets** and keep them in your secret manager:
   ```bash
   docker run --rm projectx:<tag> projectx generate-keys
   ```
   `PX_VAULT_MASTER_KEY` encrypts every stored platform token. **If you lose it, every connected account must be
   reconnected.** Back it up separately from the database.
2. **Create the database** with a non-superuser application role. Superusers bypass row-level security, which is
   what keeps businesses apart:
   ```sql
   CREATE ROLE projectx LOGIN PASSWORD '…' NOSUPERUSER NOBYPASSRLS;
   CREATE DATABASE projectx OWNER projectx;
   \c projectx
   CREATE EXTENSION citext; CREATE EXTENSION pgcrypto; CREATE EXTENSION vector; CREATE EXTENSION pg_trgm;
   ```
   (Extensions need a superuser once; the app never does.)
3. **Create a private bucket** (AWS S3, Cloudflare R2, MinIO, Backblaze B2). Block public access. Files are served
   only through short-lived presigned URLs and stored with server-side encryption.
4. **Pick a mail provider** (Postmark, SES, Resend, Mailgun…). Sign-up, password reset, invites, double opt-in
   and newsletters depend on it. Set SPF, DKIM and DMARC for the sending domain.

## 3. Configuration

Everything is an environment variable prefixed `PX_`. The service refuses to start in `staging`/`prod` with
unsafe values (development keys, plain-http URLs, no real mail server, S3 without a bucket).

**Required**

| Variable | Notes |
|---|---|
| `PX_ENV` | `prod` (or `staging`) |
| `PX_BASE_URL` | Public https URL of the API: tracked links, landing pages, OAuth callbacks, webhooks |
| `PX_WEB_URL` | Public https URL of the cockpit (same as `PX_BASE_URL` when the API serves it) |
| `PX_DATABASE_URL` | `postgresql+asyncpg://projectx:…@host:5432/projectx` (TLS: add `?ssl=require`) |
| `PX_SECRET_KEY`, `PX_VAULT_MASTER_KEY` | from `projectx generate-keys` |
| `PX_SMTP_HOST`, `PX_SMTP_PORT`, `PX_SMTP_USERNAME`, `PX_SMTP_PASSWORD`, `PX_SMTP_STARTTLS`/`PX_SMTP_USE_TLS`, `PX_EMAIL_FROM` | mail provider |
| `PX_BLOB_BACKEND=s3`, `PX_S3_BUCKET`, `PX_S3_REGION`, `PX_S3_ACCESS_KEY_ID`, `PX_S3_SECRET_ACCESS_KEY` | `PX_S3_ENDPOINT_URL` for non-AWS stores |
| `PX_FORWARDED_ALLOW_IPS` | your load balancer's IPs/CIDRs, so rate limits see real client IPs. Never `*` if the API is reachable directly |

**Bounces of mail sent from the platform's address** (optional). A business without its own mailbox or mail server
sends from `PX_EMAIL_FROM`; reports that a mail couldn't be delivered come back to the platform. Set
`PX_BOUNCE_ADDRESS` (the envelope sender those reports go to; default the From address) and a mailbox to read them
from: `PX_BOUNCE_IMAP_HOST`, `PX_BOUNCE_IMAP_PORT` (993), `PX_BOUNCE_IMAP_USERNAME`, `PX_BOUNCE_IMAP_PASSWORD`. It is
read every 10 minutes and never changed. This works where the mail provider returns reports by mail (some send
them on to the envelope sender; check yours). Resend, Postmark, SendGrid and Mailgun report bounces by webhook
instead: register `{BASE}/webhooks/mail/resend`, `{BASE}/webhooks/mail/postmark`, `{BASE}/webhooks/mail/sendgrid` or
`{BASE}/webhooks/mail/mailgun` for bounce events and set the matching secret: `PX_RESEND_WEBHOOK_SECRET` (the
webhook's `whsec_…` signing secret), `PX_POSTMARK_WEBHOOK_PASSWORD` (give the Postmark webhook a basic-auth user
name and this password), `PX_SENDGRID_WEBHOOK_PUBLIC_KEY` (the signed event webhook's verification key) or
`PX_MAILGUN_WEBHOOK_SIGNING_KEY`. Without its secret a webhook answers 404.

**AI models** (without keys the app uses deterministic offline drafts)

Open-weight models do the everyday work; Claude does only hard jobs. Point `PX_OPENAI_COMPAT_BASE_URL` at any
OpenAI-compatible server (vLLM, Ollama, or a hosted open-model provider) and set `PX_LLM_SMALL`, `PX_LLM_MID`,
`PX_LLM_FRONTIER` to `openai:<model>`. Set `PX_ANTHROPIC_API_KEY` and `PX_LLM_HARD=anthropic:claude-opus-5-5` for
hard jobs (code requests them with `hard=True`). `PX_LLM_CLAUDE_FOR_HARD_ONLY=true` (default) makes the gateway
refuse an anthropic model for any other job, even if a rung is set to one. Memory never leaves the database: each call
sends only the few notes it needs, and providers keep nothing between calls.
`PX_LLM_DEFAULT_DAILY_CAP_USD` bounds spend per business per day on top of each plan's cap.

**Platforms** (each is optional; unset ones show "not configured" in Channels)

| Platform | Variables | Callback / webhook URL to register |
|---|---|---|
| Meta (Facebook, Instagram), WhatsApp | `PX_META_APP_ID`, `PX_META_APP_SECRET`, `PX_META_WEBHOOK_VERIFY_TOKEN` | OAuth `{BASE}/oauth/facebook/callback`, `{BASE}/oauth/instagram/callback`; webhook `{BASE}/webhooks/meta`; data deletion `{BASE}/webhooks/meta/data-deletion` |
| Threads | `PX_THREADS_APP_ID`, `PX_THREADS_APP_SECRET` | `{BASE}/oauth/threads/callback` |
| X | `PX_X_CLIENT_ID`, `PX_X_CLIENT_SECRET` | `{BASE}/oauth/x/callback` |
| LinkedIn | `PX_LINKEDIN_CLIENT_ID`, `PX_LINKEDIN_CLIENT_SECRET` | `{BASE}/oauth/linkedin/callback` |
| TikTok | `PX_TIKTOK_CLIENT_KEY`, `PX_TIKTOK_CLIENT_SECRET` | `{BASE}/oauth/tiktok/callback` |
| YouTube, Google Ads | `PX_GOOGLE_CLIENT_ID`, `PX_GOOGLE_CLIENT_SECRET`, `PX_GOOGLE_ADS_DEVELOPER_TOKEN`. YouTube uploads count against this Google project, shared by every business: by default 100 a day and 100 a minute (Google's figures, Dec 2026), so ask Google for more before launch | `{BASE}/oauth/youtube/callback` |
| Stripe "ours" (Connect, for founders who don't bring keys) | `PX_STRIPE_SECRET_KEY`, `PX_STRIPE_CONNECT_WEBHOOK_SECRET`, optional `PX_STRIPE_APPLICATION_FEE_BP` (platform cut, basis points) | Connect webhook `{BASE}/webhooks/stripe/connect` (events: account.updated, checkout.session.completed, invoice.paid, customer.subscription.*, charge.refunded) |
| Stripe "own keys" | set per business at `PUT /api/v1/b/{id}/integrations/stripe` | the business adds `{BASE}/webhooks/stripe/{business-slug}` in its Stripe dashboard |
| Razorpay, PayPal (invoices paid through the business's own account) | set per business in Settings → Business → Payments | the business adds `{BASE}/webhooks/razorpay/{business-slug}` or `{BASE}/webhooks/paypal/{business-slug}`; collection does not depend on them (payments are also checked by polling) |
| Google Calendar | same Google client; enable the Google Calendar API, scope `calendar.events` | `{BASE}/oauth/calendar/google/callback` |
| Microsoft Outlook calendar | `PX_MICROSOFT_CLIENT_ID`, `PX_MICROSOFT_CLIENT_SECRET` (Entra app, any account type, delegated `Calendars.ReadWrite`, `User.Read`, `offline_access`) | `{BASE}/oauth/calendar/microsoft/callback` |
| The business's own mailbox (Gmail, Outlook) | the Google client (enable the Gmail API; scopes `gmail.readonly`, `gmail.send`; Google's verification is needed for these) and the Microsoft client (delegated `Mail.Read`, `Mail.Send`, `User.Read`, `offline_access`) | `{BASE}/oauth/mail/google/callback`, `{BASE}/oauth/mail/microsoft/callback` |
| Connected apps (Slack, Notion, HubSpot… see `docs/CONNECTORS.md`) | `PX_OAUTH_CLIENT_IDS` and `PX_OAUTH_CLIENT_SECRETS`, JSON by provider key, e.g. `{"slack": "123.456"}`; Google and Microsoft apps use the clients above; in the Google project, enable the API of each Google app offered (Drive, Docs, Sheets, Gmail, Analytics Data, Search Console, Forms, Chat, Meet REST, Admin SDK), and fill in the Chat API's configuration page once (an app name and picture), which Google asks for before any Chat call. A business can also bring its own client in Settings → Apps | one address for every app: `{BASE}/oauth/apps/callback` |
| Approvals on the founder's WhatsApp (the platform's own sender) | `PX_FOUNDER_WHATSAPP_TOKEN`, `PX_FOUNDER_WHATSAPP_NUMBER_ID`, `PX_FOUNDER_WHATSAPP_APP_SECRET`, `PX_FOUNDER_WHATSAPP_VERIFY_TOKEN`, optional `PX_FOUNDER_WHATSAPP_TEMPLATE` | webhook `{BASE}/webhooks/founder/whatsapp` (Meta checks it with the verify token; messages are checked with the app secret) |
| Pinterest | `PX_PINTEREST_APP_ID`, `PX_PINTEREST_APP_SECRET` | `{BASE}/oauth/pinterest/callback` |
| Telegram | `PX_TELEGRAM_WEBHOOK_SECRET` | set per bot automatically: `{BASE}/webhooks/telegram/{account-id}` |
| Discord bot | `PX_DISCORD_APPLICATION_ID`, `PX_DISCORD_PUBLIC_KEY`, `PX_DISCORD_BOT_TOKEN`, `PX_DISCORD_CLIENT_SECRET` | interactions `{BASE}/webhooks/discord/interactions`; redirect `{BASE}/oauth/discord/bot/callback`; then run `projectx discord-commands` once |

**Billing (Dodo Payments)**: `PX_DODO_API_KEY`, `PX_DODO_WEBHOOK_SECRET`, `PX_DODO_ENVIRONMENT=live_mode`,
`PX_DODO_PRODUCT_IDS={"autopilot":"pdt_…","growth":"pdt_…","scale":"pdt_…"}`, and `PX_DODO_AD_SHARE_EVENT` for the
usage meter. Webhook: `{BASE}/webhooks/billing/dodo`.

Customers' own payment providers (Stripe, Razorpay, Dodo) are set per business in Settings → Business → Payments;
their webhook URL is shown there: `{BASE}/webhooks/payments/{provider}/{business-slug}` (a payment that closes a
deal). Every webhook checks its signature before reading anything; a test fails if a sign-in callback or a webhook
is missing from this page.

### Programs the toolbox starts

The image installs them. On a server set up by hand, install LibreOffice (the writer, calc and impress parts are
enough; no windows are needed), FFmpeg and Tesseract, and put `soffice`, `ffmpeg`, `ffprobe` and `tesseract` on the
path. A missing one only switches its own tools off; the desk's Toolbox page says which. Where the machine lets an
ordinary process run `unshare -rn`, the toolbox opens every outside file with the network switched off; in a
container that needs unprivileged user namespaces to be allowed. The same page says whether it is on.

## 4. Releasing

1. Build and push the image (CI builds and smoke-tests it on every push to `main`).
2. Run `projectx migrate` with the new image. Migrations are additive and safe to run while the old version serves.
3. Roll the API, then the workers. Workers finish or release their current job on SIGTERM; leases expire on their
   own if a worker dies, and another worker picks the job up.

Health checks: `GET /healthz` (process up) and `GET /readyz` (database reachable). Use `/readyz` for load-balancer
readiness and `/healthz` for liveness.

## 5. Operating it

- **Backups**: daily Postgres snapshots plus point-in-time recovery; versioning on the bucket. Test a restore.
  Back up `PX_VAULT_MASTER_KEY` separately.
- **The ledger** is append-only and hash-chained per business. `projectx verify-ledger <business_id>` (or
  Settings → Activity log → Verify) proves it hasn't been altered.
- **Logs** are structured JSON in production (`PX_LOG_JSON=true`), one line per request with a request id that is
  also returned in the `X-Request-Id` header and in error responses.
- **Scaling**: API instances are stateless. Add workers when jobs queue up (`SELECT kind, count(*) FROM jobs WHERE
  status = 'queued' GROUP BY kind`). Each worker runs `PX_WORKER_CONCURRENCY` jobs at once.
- **Changing the main secret**: put the old value at the front of `PX_SECRET_KEYS_OLD` (a JSON list) and the new one in
  `PX_SECRET_KEY`. Nobody is signed out, and links and forms already sent keep working. Never drop the last value in the
  list: stored hashes come from it. `PX_VAULT_MASTER_KEY` is separate: changing it needs every key wrapped again.
- **Models need a price**: outside development the server refuses to start when a model it is set to use has no known
  price; give it in `PX_LLM_PRICES` (0 is a price).
- **Hearing about trouble**: set `PX_OPS_EMAIL`, and point an outside monitor at `/healthz/deep` (503 when work is not
  being done). Staff see every check at `/api/v1/platform/health`.
- **How long records are kept**: `backend/src/projectx/spine/retention.py` is the one list.
- **Data requests**: exports and erasures run from Settings → Privacy, and Meta's data-deletion callback is
  handled automatically.

## 6. Security checklist

- [ ] TLS everywhere; HSTS on the load balancer
- [ ] App role is `NOSUPERUSER NOBYPASSRLS`; database not reachable from the internet
- [ ] Bucket private, encrypted, versioned
- [ ] `PX_FORWARDED_ALLOW_IPS` set to the load balancer only
- [ ] Secrets in a secret manager, not in the image or repository
- [ ] Platform apps in live mode only after their reviews pass; webhooks verified (all handlers check signatures)
- [ ] Alerts on 5xx rate, job failures (`status = 'dead'`) and `/readyz`


## Per-business tools ("own keys" or "ours")

Every outside tool is listed at `GET /api/v1/b/{id}/integrations` with the fields it needs. A business owner can:
`PUT /integrations/{tool}` with `{"values": {...}}` to use its own keys (tested live, sealed in the vault, never
returned; only the last four characters are shown), `POST /integrations/{tool}/platform` to use the platform's
(Stripe returns a Connect onboarding link; `POST /integrations/stripe/refresh` re-checks it), or `DELETE` to turn it
off. Tools today: Stripe, Razorpay, SMTP (own sending domain), an OpenAI-compatible open-model server, Claude (hard
jobs only). Adding one is a single `register_tool(...)` in `spine/integrations/`.
