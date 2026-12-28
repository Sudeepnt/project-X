# Live: who is doing what right now

Asked for by the owner on 2026-12-28: a look at every department and every agent as they work, and for a client also
what the Project X people are doing for them. This file says what the screens show, where it comes from, and what a new
agent or kind of work needs so that it appears by itself.

## The screens

| Who | Where | What |
|---|---|---|
| Client | Home, under the greeting | the next meeting, and what needs a yes, who is at work, what is with us and what is done today, each one press away |
| Client | Home, "What everyone is doing" | one row per department and one for our people: the thing it is on, what is wrong there, what waits |
| Client | `/b/<id>/live` | the chart: the owner, their team and their assistant on top, then each department with its agents as small signs, and our people among them |
| Client | `/b/<id>/live?view=day` | today by the hour: a line for the meetings, each department, each of our people and each of their own team |
| Client | `/b/<id>/live/<department>?view=day` | the same for one department, a line per agent |
| Client | `/b/<id>/live/<department>` | its goal, what it learned, who works there, a board of five columns, and the latest real work of up to four agents, word for word |
| Client | `/b/<id>/live/projectx` | our people: who, at their desk or not, what they hold, what they did and how long it took |
| Our employees | `/desk/floor` | everyone of us (here, on what, for whom, how full), our day by the hour, and every client with what waits and what its agents did last |
| Our employees | `/desk/floor?business=<id>` | a client's own chart, day and boards, without their customers' names or words |

## What the words mean

- **Working**: the agent has something under way that it can move on. What waits for a customer, a supplier or a date is
  shown under "Waiting for others" and not counted as working.
- **Needs you**: a card waits for the business's yes. **With Project X**: a card or a question is with our people.
- **Right now** (the beating dot, the moving bar): only while a job runs this very moment. A bar with a length is drawn only
  where the steps can be counted. Nothing moves for show, and no work is made up to fill a column.
- **Here now**: the person used the product in the last few minutes. It is read from their session, never tracked further.

## The day by the hour

`backend/src/projectx/spine/floor/day.py` reads one day, midnight to midnight where the business is (on the desk: where the
reader is). Work that ended within half an hour of each other is one block: the last piece speaks for it, with "and 3 more".
Meetings and planned work keep their own hour. A regular check is told only where nothing else was written down. **Done**
stands behind the line of the present, **planned** ahead of it as an outline, **asked for a yes** is amber, **late** is red,
and the word is always in what the block says of itself, never in the colour alone. Nothing is planned for show: it comes
from the calendar, the posts with a time, the jobs with a time and each department's `at_work`. The screen is
`web/src/components/floor/day.tsx`.

## Where it comes from

`backend/src/projectx/spine/floor/`: `board.py` (a department's agents and columns), `people.py` (the client's own people
and ours), `screens.py` (the little windows), `day.py` (the day by the hour), `agents.py` (which agent did it, and how to say it), `api.py` and `desk.py`
(the client's and our side). Nothing is stored for it: it reads the cards, the help items, the jobs, the ledger, and each
department's `at_work` (`modules/<department>/at_work.py`), which names what that department has under way or planned.

The page asks one light question every four seconds (`/floor/pulse`: three counts and a mark) and reads the rest again only
when the mark changed. The screens are `web/src/components/floor/` (shared), `web/src/hubs/live` and `web/src/deskhubs/floor`.
Cards fly from one column to the next because they keep one key all the way: `components/floor/glide.ts`.

## Who sees what

- Someone let into some departments sees those only; pay and job candidates stay with the owner and admins.
- Our own people see kinds, counts and times of a client. Free words that could name a customer are marked `private_step`
  on the item and are left out; "your" becomes "their".

## When something new comes

- **A new agent** (a pack): it appears on the chart by itself, with a plain sign until it gets one in
  `components/floor/marks.tsx`. Give it a short name in `SHORT` (`agents.py`) when its title is long.
- **A new job or event**: say what it is in `JOBS` or `EVENTS` (`agents.py`). A test names the ones nobody listed.
- **A new kind of work that takes time**: return it from the department's `at_work`.
- **A new kind of card to show in a window**: a shape in `screens.py` and in `components/floor/screens.tsx`.
