# How to run a simulation

The simulation engine (`backend/src/projectx/modules/strategy/engine/`) takes a business's own records and runs at
least 10,000 possible futures, then says what is likely: ranges, the odds of each goal, what would move the answer
most, and how far to trust it. The numbers come only from code. A model may read a plain-words question and reword
the answer, but a reworded answer is thrown away if any figure in it changed. Missing data is reported as missing,
never guessed.

Every call below is under `/api/v1/b/{business_id}/strategy`, signed in as someone in the business. None of them
changes the business. `/engine/run` and `/engine/ask` store the run they did so it can be listed later.

Two things sit on top of the engine and are described further down: the opinions it gives by itself, and asking
it anything in plain words as two steps (`/engine/questions`), which is what the screens use.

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

## What it reads: every department, as it is now

Every run reads the business's records again; nothing is copied aside. `engine/knows.py` is the list, by department:
what is read, what it is used for, how many there are, the newest one, and what to add when there is nothing. A
department adds its own line with `register(Known(...))` from its module. `GET /world/knows` returns it, and the screen is What if →
"What it knows": each department is up to date, getting old, empty, or stopped (a connected tool that broke).

Besides the averages, a run starts from what is already on its way (`engine/ahead.py`), so an empty order book and one
with ten offers out are not the same: open deals with their own amount and age, contacts that haven't become a deal yet,
work sold and not billed, bills, tax and pay already booked, people who join or leave, and prices rising in that country.
With too few closed deals to tell how long one takes, the open deals are left out and the answer says so. An amount in
another currency counts only when its rate is known.

## The world outside: what came out, and what it means for this business

If something is released that does what a client sells, they hear it from us, with what it could cost them and what to
charge instead. It runs by itself, daily and whenever the business changes what it sells.

1. **What the business sells** (`strategy/sells.py`) is read from its price list, website, brand book and won deals,
   and matched to kinds of work (`spine/world/work.py`: 'data and lead lists', 'bookkeeping', 'translation', ...).
2. **Collecting** (`spine/world/collect.py`) is shared by all clients. It reads free public sources that need no key:
   Hacker News, world news (GDELT), GitHub, and any news feed our staff add. Every product shown on Hacker News in the
   last month comes in one answer, with no words sent. Elsewhere only the general words for a kind of work are sent out,
   never who asks. Words a client adds are sent as typed; the screen says so, and anything with an e-mail address or a
   long number is refused. When a source asks us to slow down we wait once, then leave it until the next round.
3. **Weighing** (`spine/world/weigh.py`) is plain code over word lists. Text by strangers is cut, cleaned and matched. It
   is never run, never followed and never given to a model. Wrong is worse than late, because a client may lower a price
   because of it. So a release is told at once (marked "Not checked by a person yet") only when its title plainly says the
   work, **and** a known maker, a company's own launch, or two separate sites stand behind it. Everything else waits for
   our people on the desk. Votes and stars never count alone: they can be bought. Adult and gambling pages are dropped.
   A word that means one thing on a price list and another in the news ("training", "architecture") is marked `loose` in
   `work.py` and proves nothing in a story.
4. **What it means** (`strategy/outside.py`) comes only from the business's own figures: how much of the money won came
   from that work, what is lost if 1 in 10, 1 in 4 or half of those customers go, and the price that earns more than
   leaving it. Nobody can know yet how many will go, so the reader picks, and an answer that rests on it is never marked
   "Trust this". Once enough deals have closed since it came out, the real drop in wins is used instead.
5. **Telling them**: a notice (one a day at most), the first opinion on Home, and What if → "World outside". From there a
   price is lowered as a test on half of the new proposals, or for everyone after a yes. Nothing changes by itself.

Price rises (World Bank) and exchange rates (European Central Bank) come in the same way and are shown with their source
and date. A figure too old to use is left out.

| Call | What it does |
|---|---|
| `GET /world`, `GET /world/answered` | What came out for this business with its meaning, what is watched, the public figures; and what was answered |
| `GET /world/knows` | Every department: what is read and how fresh it is |
| `POST /world/{id}/answer` `{"answer": "watching"}` or `not_us` | Keep an eye on it, or not about us |
| `POST /world/{id}/price` | A lower price for one line: a test, or a card that waits for a yes |
| `POST /world/watch`, `DELETE /world/watch/{id}` | Watch a kind of work, own words or a price page (read once a day), or stop |
| `POST /world/look` | Look again now |
| `/api/v1/bench/world...` | The desk: check, leave out or add an item, the sources and their state, feeds (staff), one client's list |

Switch it off with `PX_WORLD_ENABLED=false`. A new source is one `register(Source(...))` in `spine/world/sources.py`; a new
kind of work is one entry in `spine/world/work.py`.

## Opinions it gives by itself

The simulation does not wait to be asked. A schedule queues one small job per active business (once per local
day; the schedule never does a business's work itself), and a new or changed goal, or a campaign that starts or
stops, queues a look a couple of minutes later. Each look (`engine/opinions.py`):

1. Sets every opinion whose date has passed beside what really happened and marks it `held`, `missed` or
   `cannot_tell`, with one sentence saying why.
2. Takes a fingerprint of the business's numbers (counts and sums of what the engine reads, the active goal,
   the engine's version). If it is the same as at the last look, it stops there: nothing is run. After seven days
   it looks again anyway, because a deadline has come closer.
3. Otherwise runs the standing questions and keeps **at most three opinions**, one per slot: something new outside
   that does what the business sells, the goal's chance as things are, the smallest single change that would get there, one campaign worth a look (one that could stop
   without hurting the goal, or the one the goal leans on), the next three months, whether the cash lasts, or,
   with nothing to go on, one line saying what to record. Never a figure it could not work out.

No model is called anywhere in this path, so an automatic look costs no AI money whether or not anything changed.
The sentences are written by code from the engine's numbers.

Each opinion carries: what it says (an estimate with its chance in tenths, "about a 6 in 10 chance", never a
certainty and never advice from a professional), why, how far to trust it and the reason, what it is based on,
what would make it surer, the guesses it rests on, one thing to do, what set the look off (`daily`, `goal`,
`campaign`, `asked`), the date it will be checked and, later, how it held up. A new opinion replaces the old one
in its slot only when it really says something different (a chance that moved a point or two is the same
opinion); the old one is kept as history and is still checked on its date.

An opinion never acts. Its one thing to do is a link: open a screen (the goal), or try a what-if. Whatever a
person then decides on that screen goes through the usual decision cards. A new warning (the goal very unlikely,
the cash likely to run out) also sends the owner a notification.

| Call | What it answers |
|---|---|
| `GET /engine/opinions` | The opinions that stand today, when the numbers were last looked at, what set the last look off, and the track record (`track.checked`, `track.held`) |
| `GET /engine/opinions/earlier` | Opinions that were replaced, newest first, each with how it held up (`cursor`, `limit`) |
| `POST /engine/opinions/look` | Queue a fresh look now (editor or above). It still stops early when nothing changed |

## Ask anything, in two steps

Asking does not wait on a long request. One function is the front door for every surface
(`spine/whatif.py`: the What if page, the cockpit, the employee desk, and later a chat channel or voice):

1. `POST /engine/questions` `{"text": "What if I hire two people at 40,000 a month each from March?"}` stores the
   question with status `queued`, queues a job and answers at once (202) with the question's `id`.
2. `GET /engine/questions/{id}` returns the question as it stands. While the job works it is `queued` or
   `running`; then it is one of:
   - `answered`: `answer` holds the engine's result (`headline`, `lines`, `compared` with the same futures as
     things are now, `trust`, the guesses in `assumed`, what could not be worked out in `unavailable`), and
     `understood` is one line written by code, "What I ran: ...", so a misreading is plain to see;
   - `needs_more`: one thing the person has to say ("What would each person cost a month?");
   - `cannot`: it can't be simulated, with a plain `reply` and, in `missing`, what would have to be on record;
   - `failed`: something broke; ask again.

`GET /engine/questions` lists questions and answers, newest first (`cursor`, `limit`). Every question is kept,
also the ones that did not run. `GET /engine/what-ifs` lists what can be asked, with a question to try for each.
A button can ask without words: `{"what": {"campaign": {"changes": [{"source": "campaign:...", "scale": 0}]}}}`
is checked against the same form and run with no model at all.

What a model does, and nothing else: it reads the question into a form (one optional part per what-if), and it
may reword the finished answer. The question reaches it as data between markers the text cannot close; the
instructions never contain it. Code then:

- refuses any figure in the form that is not in the person's own words (a hire with no pay is asked back, not
  given a made-up salary);
- only changes what has been measured, and says what to record otherwise;
- runs the engine and writes the answer; a reworded sentence is thrown away if it holds a figure, a number word
  or a promise the engine's own words lack, and the screens draw their figures from the engine's answer anyway.

Both calls go through the AI gateway on the small model with a small limit, are counted against the business's
own usage and daily cap, and identical questions reuse the first reading. With no model, or when the business has
used its AI allowance for the day, the built-in reader with fixed rules is used instead (`reader` says which:
`model`, `rules`, `exact` for a button, `cache` when the same words about the same numbers were already
answered that day and nothing was run again). A business gets 300 questions a day, of which at most 40 from our
own people.

E-mail addresses and phone numbers are taken out of a question before it is stored or read. No ledger event
carries the words: events hold ids, who asked as what (`member`, `operator`, `staff`), the outcome and the
what-ifs used.

### What can be asked: a registry each department adds to

`engine/whatifs.py` holds the things that can be simulated. Each entry names the department that owns the
numbers, the fields a question fills in, and the code that turns those fields into the engine's settings or says
why it can't. Today: a target to check; more or fewer leads; a campaign or channel stopped, halved, doubled or
funded (also "the ads" in general); more ad money; a price change; hiring (count, cost each, the month they
start); a change in costs; the biggest repeating customer leaving; whether the cash lasts, or money put in;
fewer customers cancelling; a nudge to any one measured number.

A department adds its own by calling `register(WhatIf(...))` from its module: the form the model fills in, the
built-in reader, the ideas on screen and the "what I ran" line all follow from the registry. A question that
names no target is checked against the active goal when the change can move it.

Not simulated, and said so plainly: followers, reach, ratings, tax, and anything else no entry covers. A customer
leaving is the largest retainer or subscription ending; one-time work is not tied to a customer in the records
the engine reads, and the answer says that.

### Our own people

Someone on our team may ask about a client business: an operator only for a business they are the named person
or the backup for, staff for any active business. Anyone else is told the business isn't there (404).

| Call | What it does |
|---|---|
| `GET /api/v1/bench/what-if/businesses` | The businesses this person may ask about (`search`, `limit`) |
| `GET /api/v1/bench/what-if/{business_id}` | That business's current opinions and what can be asked |
| `POST /api/v1/bench/what-if/{business_id}/questions` | Ask; stored with who asked |
| `GET /api/v1/bench/what-if/{business_id}/questions`, `.../{id}` | What our people asked about it, and one answer |

Our people see only what was asked from the desk, never the business's own questions. The business sees every
question our people asked, with who asked it. Inside a business, owners and admins see everyone's questions;
other members see their own and the desk's.

## Older endpoints

`POST /engine/ask` is the one-step way of asking (the whole answer in one request). It still works and is what
older callers use; new screens use `/engine/questions`.


`POST /simulate`, `POST /simulate/ask` and `GET /simulate/baseline` are the first version (`strategy/simulation.py`).
They are kept until the owner says to retire them; new work uses `/engine/...`.
