# Social media posts: how a post goes from an idea to being out

One place for how posting works, for whoever changes it next. The code is in `backend/src/projectx/modules/gtm/`
(`content/`, `channels/`, `publishing_api.py`, `posts_desk.py`) and `web/src/components/posts/`.

## The path

1. **It starts** as someone's own words (`POST /gtm/content` with `words`: nothing is rewritten), an idea AI writes
   from, a campaign's plan, or a long piece split into posts.
2. **Each platform gets its own version** (`ContentVariant`): the text cut to its limit, a long text as a thread where
   that exists, their own files, or a picture we draw in the brand's colours where words alone aren't enough.
3. **Checks** run: brand, claims, the same text posted before, the platform's limits. A failed check stops it.
4. **One card asks for a yes** (`gtm.publish_post`), or one per platform a person has to post on by hand
   (`gtm.publish_manual`). The yes covers the exact words and pictures (`content/approval.py`); an edit asks again.
   So every place that takes the yes shows all of it: each part of a thread and each picture, on the post itself and on
   the card in "Waiting for you" (`web/src/__tests__/postCard.test.tsx`).
5. **It goes out** at its time (`Post` rows and `gtm.publish` jobs), is read back, and its numbers come in.

## Where a post stands

`content/schedule.py` `standings()` gives one word per post; `web/src/components/posts/words.ts` gives that word its
sentence on the screen. Add a state in both places (a screen shows an unknown one as it is, it never breaks).

`writing` · `to_approve` · `with_us` (our people are reviewing it; the client can take it back) · `by_hand` ·
`needs_picture` · `blocked` · `turned_down` · `missed` · `scheduled` · `unsure` (the platform never answered: a person
looks) · `failed` · `published` · `removed` · `archived` · `draft`

## What a person can do

| Act | Call | What it does |
|---|---|---|
| Change the time, post now | `PATCH /content/{id}` `planned_for` | Moves the queued posts or the waiting card. A post nobody can approve any more is asked about again. A blackout date in the business's own rules refuses it |
| Stop | `POST /content/{id}/stop` | Nothing more goes out; the draft stays |
| Put away | `POST /content/{id}/archive` | The same, and it leaves the calendar |
| Check again | `POST /content/{id}/check` | Runs the checks on the words as they are and asks for a yes |
| Take down | `POST /posts/{id}/take-down` | Deletes it on the platform; `gone: true` when the person did it there |
| Try again | `POST /posts/{id}/retry` | Only a failed one. One that may be out needs the person's word first |

## Which account

`channels/accounts.py` `posting_accounts()`: the account chosen with "Send posts here", else the first connected. A
practice account counts only where no real one was ever connected. If the chosen one's login ran out, posts wait.

## Our employees

`/api/v1/bench/posts` (`posts_desk.py`): counts, times and platforms for the businesses a person looks after, never a
title or a word. They can send a failed post again and remind the client, once a day for each thing. Staff also read
`/platforms`: for each platform whether our app is set up, which settings are missing (names only) and the address to
register. `docs/DEPLOY.md` has the same list with the webhooks.
