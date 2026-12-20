# How to run a simulation

The simulation engine (`backend/src/projectx/modules/strategy/engine/`) takes a business's own records and runs at
least 10,000 possible futures, then says what is likely: ranges, the odds of each goal, what would move the answer
most, and how far to trust it. The numbers come only from code. A model may read a plain-words question and reword
the answer, but a reworded answer is thrown away if any figure in it changed. Missing data is reported as missing,
never guessed.

Every call below is under `/api/v1/b/{business_id}/strategy`, signed in as someone in the business. None of them
changes the business. `/engine/run` and `/engine/ask` store the run they did so it can be listed later.

## Try it locally

In a cloud session the start hook has already set up Postgres and the backend packages (`infra/scripts/cloud-start.sh`;
`PX_PG_PORT` is the port it uses). Then:

```bash
cd backend
export PX_DATABASE_URL=postgresql+asyncpg://projectx:projectx@localhost:5433/projectx   # your database's port
uv run projectx migrate
uv run projectx seed-demo        # a practice newsletter business: 30 days of contacts and a subscriber goal
uv run projectx api --port 8010
```

Sign in with `POST /api/v1/auth/login` and the e-mail and password `seed-demo` printed (send the `csrf_token` it
returns back as `X-CSRF-Token` on every POST), find the business with `GET /api/v1/businesses`, then use the calls
below.

## The calls

| Call | What it answers |
|---|---|
| `GET /engine/defaults` | The three questions every business gets without asking: the odds of its active goal, the next three months as ranges, and the smallest single change that gets the goal to 80% likely |
| `POST /engine/ask` `{"text": "..."}` | A question in plain words, e.g. "What if we get 30% more leads? Can we reach 600 new subscribers by March?". Answers `{"status": "asked", "reply": ...}` when it needs to know more, otherwise the run |
| `POST /engine/run` (settings below) | Exact settings, no model involved |
| `GET /engine/campaigns` | What each campaign and each channel brings: its share of new contacts, new contacts a week, and for a campaign with ads its spend a month and cost per lead |
| `POST /engine/campaigns/what-if` | Stop, scale or put money into campaigns or channels (below) |
| `GET /engine/backtest?months=3` | Did past forecasts come true: how often the ranges held, and any lean high or low |
| `GET /engine/shape?months=12` | The business's own seasons and trend, used only once there are two full years (seasons) or six months (trend) |
| `GET /drivers` | Every driver measured from the records (new leads a week, the share of new contacts who become subscribers or leads, win rate, deal size, costs and so on), each with a quality score and what is missing |
| `GET /simulations`, `GET /simulations/{id}` | Runs stored earlier |

The same question on the same day gets the same answer (the seed comes from the question). Plain-words reading goes
through the AI gateway, which keeps each answer for reuse: asking the identical words again reuses the first reading.

### Exact settings (`POST /engine/run`)

```json
{
  "months": 3,
  "levers": {"factors": {"leads_per_week": 1.3}, "from_month": 1},
  "goals": [{"kind": "new_subscribers", "target": 600, "by_month": 3, "label": "600 new subscribers"}]
}
```

- `months`: 1 to 36. `runs`: 10,000 (the least) to 100,000. `seed`: optional.
- `levers.factors`: a multiplier per driver, 0x to 10x: `leads_per_week`, `qualify_rate`, `win_rate`,
  `retainer_share`, `one_time_deal_size`, `retainer_monthly_fee`, `retainer_churn_monthly`, `paid_on_time_rate`,
  `days_to_get_paid`, `monthly_costs`. Also `from_month`, `extra_monthly_cost_minor`, `extra_leads_per_week`,
  `extra_won_deals_per_month` with `ramp_months`, and `cash_injection_minor`.
- `goals`: up to ten, each `{kind, target, by_month, label}`. Money is in minor units (paise, cents).

| Goal kind | Target | Needs on record |
|---|---|---|
| `new_subscribers`, `new_leads` | a count of people, counted as the growth goals count them | new contacts, and enough of them a week old to tell how many reach that stage. No sales needed |
| `deals_won` | a count | new contacts, leads that become deals, deals won, deal size |
| `revenue_total`, `monthly_revenue`, `mrr` | money | the same |
| `profit_total` | money | the same, and costs in the books |
| `cash_floor` | the least cash, money | the same, costs, cash on hand, how fast invoices are paid |

The active growth goal is scored by `/engine/defaults` when it is about revenue, MRR, customers or deals, new
subscribers or new leads. Awareness and reputation goals (followers, reach, ratings) are not simulated.

### Campaign what-ifs (`POST /engine/campaigns/what-if`)

```json
{"changes": [{"source": "campaign:9b2f…", "scale": 0}, {"source": "campaign:41aa…", "extra_spend_monthly_minor": 2000000}]}
```

- `source`: a key from `GET /engine/campaigns` (`campaign:<id>` or `channel:<platform>`). Campaigns or channels in
  one question, not both: a campaign's contacts also count under their channel.
- `scale`: 0 stops it, 0.5 halves it, 2 doubles it. New contacts a week move by its share times the change, and its
  ad spend (so its costs) moves with it.
- `extra_spend_monthly_minor`: more ad money a month. It buys leads at that campaign's own cost per lead, and costs
  rise by the same amount. Only for a campaign whose ads have reported leads.
- `months` and `goals` are optional: by default the active growth goal and its deadline.

The guesses this rests on are named on the card: a campaign's new contacts rise and fall with the effort put into it;
more money keeps buying leads at its own cost per lead, with no diminishing returns; its contacts become subscribers,
leads and deals at the business's usual rates. A campaign that hasn't brought anyone, or one that hasn't run, has
nothing measured to go on, and the answer says so (`{"status": "asked", "reply": ...}`). In plain words this works
too: "What if we stop posting on TikTok?", "Double the newsletter campaign", "Put 20,000 more a month into the
Instagram campaign".

### What comes back

- `card`: the answer in plain words. `headline`, `lines`, one line per goal, `changes` (the top three changes that
  really move the answer, each a real effect beyond its own margin of error) and `confidence`.
- `result`: `status` (`ok` or `needs_data` with `missing`), `monthly` ranges (p10, p50, p90) for revenue, recurring
  revenue, cash, profit, new contacts, new subscribers and new leads, whichever can be worked out, `totals`,
  `goals` (each with `probability` and its `low`/`high` margin, or `probability: null` and the `reason`), and
  `unavailable` (what can't be worked out yet, and why).
- `sensitivity`: every driver's effect on the answer, `confidence` (high, medium, low or none, with reasons: under 8
  weeks of history it is at most low, under 26 at most medium), and `data` (the data quality score and what is
  missing).
- `compared`, for any question that changes something (a campaign, a price, a hire): the same futures run as things
  are now, with the typical new contacts, subscribers, leads, revenue and profit and each goal's odds before and
  after. The card's second line says it in words ("Compared with carrying on as now… new contacts about 17 instead of
  224").

## Older endpoints

`POST /simulate`, `POST /simulate/ask` and `GET /simulate/baseline` are the first version (`strategy/simulation.py`).
They are kept until the owner says to retire them; new work uses `/engine/...`.
