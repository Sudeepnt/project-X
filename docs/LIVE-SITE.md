# The living website

A client's website that notices a visitor, remembers them, and leads them back to what they looked at. It never
lies to them: no countdowns, no made-up scarcity, no invented reviews, and the same price for everyone.

## What a visitor experiences

- **First visit.** The published page, exactly as the founder approved it. The footer says the site remembers what
  they look at, with a link "What this site remembers".
- **They read about a service** (it was on screen on its own, the pointer rested on it, they clicked or tapped it,
  or they pressed "Ask about this"). The main button now asks about that service, and a small line at the foot of
  the screen offers to ask about it. Cards that were merely on the screen together are not interest in any of them.
- **They come back.** A line under the menu welcomes them back and names the service; that service is first in the
  list; what customers say moves up next to it. One nudge at a time, each with a limit on how often it may appear,
  and a "Hide" that hides it for good.
- **They write.** The contact form says what it is about. After that the pushing stops: a thank-you instead.
- **They can always** read exactly what is remembered, make the site forget them at once, or ask to be remembered
  again.

## The rules it is built on

1. **The page is the same for everyone and can be cached.** It never sets a cookie and never reads one. What is
   personal comes from one small call the page's script makes to the site's own address; that answer is never
   cached and never shared.
2. **No AI while a visitor waits.** What to show is chosen by plain code from a short list of nudges
   (`modules/product/live_nudges.py`). A new nudge is a new entry in that list.
3. **Only approved words.** A line reaches a visitor only after the founder said yes to it on a decision card that
   shows every line, word for word (the same publish decision the pages use; it can be undone). A pages card never
   changes the lines, and a words card never changes the pages. Switching the living site off is instant; so is
   switching it back on, because the words were already approved.
4. **A line that states a fact is read from records, or it does not show.** "We usually answer within four hours"
   appears only while the business's own answered questions prove it (at least ten in thirty days, four in five in
   time), and it comes off by itself when that stops being true. A founder cannot type the measured part.
5. **Words that pressure are refused when they are saved**: urgency, scarcity, viewer counts, discounts, any
   number. A line carries no price, so no visitor can be shown a different one.
6. **Privacy.**
   - The browser holds one random token in a first-party cookie, readable only by the server, valid only on that
     site. The memory is a database row found by the token's hash. The row holds page and service names from the
     published site, counts and dates. It never holds anything typed, an address or details of the browser.
   - Consent lives inside that row, per purpose (remember, personalise, measure, contact), with where the answer
     came from, which notice was shown and when. One function, `may(visitor, purpose)`, is asked before every
     write and every change. No row, no answer or a no all mean no, and no means the plain page.
   - Where the law needs a yes first (the business or the visitor is in such a country, the country is unknown, or
     the founder chose to ask everyone), nothing is stored until the visitor says yes. Elsewhere the footer tells
     them, and "No thanks" is one press away.
   - A browser that sends Global Privacy Control or Do Not Track is not remembered at all, and anything remembered
     before is deleted at its next visit.
   - "Forget me" deletes the row at once. Erasing a contact deletes what the website remembered about them.
   - Memory is short-lived: it is deleted a set number of days after the last visit (90 unless the founder chose
     otherwise, 7 to 365), by the daily job, in small batches. Counts are kept 25 months; they never held anyone.
7. **Machines are not visitors.** Crawlers, link previews, prefetches and command-line tools get the page and are
   never remembered or counted. A report must carry the token the page itself printed, come from the site's own
   pages, and be small (2 KB); reports and new memories are rate limited per place.
8. **One business can never read another's visitors**: every table here has `business_id` and row-level security.
9. **Nothing personal goes into the ledger.** Events say only that the living site's settings or words changed.

## What it feeds

- **The contact.** When a remembered visitor sends the form, their memory joins the contact: the team sees which
  services they looked at closely, how many visits it took and where they first came from (a tracked link or a
  campaign tag). The enquiry is recorded as a touch, so the lead score and the follow-ups the business set up work
  for website enquiries too. A known contact coming back adds one touch for the day and a note to the team.
- **The founder's numbers.** Views, visitors, who came back, what interested them, which line was followed by an
  enquiry, and (if a share of visitors is kept on the plain site) an honest comparison of living against plain,
  which says "too early to say" until both sides have a hundred visitors. Counts, never a list of people; a person
  appears only after they gave their details.
- **One list of what the business sells** (`offers`): name, kind, the price as shown, how it is bought (ask, book,
  pay). It is filled from the published site and the brand book, and is there for quotes and what-ifs to read.

## What machines read

Every published site serves `robots.txt`, `sitemap.xml` and `llms.txt` from its own address, and every page
carries structured data (JSON-LD) for the business and its offers, so search engines and AI assistants can read
what the business sells. All of it comes from the published copy only.

## Accessibility

The page template has a skip link, a main landmark, a named menu, a label for every field, one main heading on
every page, visible focus, and button words that are readable on the business's colour. Before a publish, basic
checks run (link contrast, a missing contact page, a section without a heading); a finding is a warning on the
publish card, not a wall.

## Settings

- `PX_SITES_BASE_URL`: the address client websites are served on. Set it to a different domain from the cockpit's
  so a client's site can never read the cockpit's cookies; a site asked for on the cockpit's address is then sent
  there. Unset, sites are served under the main address as before.
- For visitors to be asked by their own country, the web server in front must pass the visitor's country in a
  header (`CF-IPCountry` or `X-Vercel-IP-Country`). Without it, the business's country decides.

## Where things are

| What | Where |
|---|---|
| The list of nudges, the fixed privacy lines, the word rules | `backend/src/projectx/modules/product/live_nudges.py` |
| Memory, consent, the chooser, the one call, joining a contact, forgetting | `backend/src/projectx/modules/product/live.py` |
| The founder's numbers | `backend/src/projectx/modules/product/live_numbers.py` |
| Endpoints (public and signed in) | `backend/src/projectx/modules/product/live_api.py` |
| What the business sells | `backend/src/projectx/modules/product/offers.py` |
| robots, sitemap, llms.txt, JSON-LD, accessibility checks | `backend/src/projectx/modules/product/site_files.py` |
| The page and its script | `backend/src/projectx/templates/sites/site.html`, `live.js` |
| Tests | `backend/tests/test_live_site.py` |

## Left for later (and the door that is open)

- AI-drafted alternative wordings: a line already holds up to three wordings and a visitor stays on one; a draft
  would arrive as the same words card. Anything AI-written that addresses a visitor must carry the AI label.
- Choosing the better wording automatically: today the founder reads the counts per wording.
- Buttons that book or pay: an offer already says how it is bought and where; nudges lead to the contact page.
- More languages: the published copy carries a language and the visitor row records the browser's; the fixed
  lines and the default words are English today.
- A signed link for the draft preview: the draft is still readable by anyone who adds `?preview=1`.
