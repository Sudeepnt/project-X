# How Project X looks, and the rules that keep it so

On 2026-12-27 the owner chose [Panelo UI](https://github.com/raycanvas-ai/paneloui) (free, MIT licence) as the base of
every screen, after first sending pictures of side panels they liked. This file says how we use it, and the general
rules for good screens we hold ourselves to. A new screen follows it; a new wish changes this file and the few shared
pieces below, not a hundred pages.

## The look in one paragraph

A quiet grey ground with the menu on it, and the page as one large rounded sheet beside it. White cards with a hairline
round them. Ink (almost black) for the words and for the one main button; indigo for what is chosen, switched on, a link
or the first line in a chart. Soft tones (violet, green, blue, cyan, orange, yellow) for people, steps of a deal and
kinds of work, always beside a word. One typeface for everything, and a bookish serif only for the welcome.

## Where it lives

| What | File |
|---|---|
| Panelo's own parts, copied in, with its licence and what we changed | `web/src/components/panelo/` |
| Colours, type, corners, shadows (light and dark) | `web/src/styles.css` |
| Buttons, fields, sheets, badges, tabs, empty states | `web/src/components/ui/index.tsx` |
| Menus; questions that need a yes | `web/src/components/ui/menu.tsx`, `confirm.tsx` |
| Avatars, letter tiles, step dots, small rings | `web/src/components/ui/marks.tsx` |
| Small shared parts (tab bars, figures, sections, tables, meters) | `web/src/components/kit.tsx` |
| Charts and number cards | `web/src/components/charts/index.tsx` |
| The frame: menu, sheet, phone bars, for clients and for our employees | `web/src/components/layout/` |
| Pages people without an account open | `web/src/components/public.tsx`, `halftone.tsx` |
| Pages and emails the server makes | `backend/src/projectx/spine/look.py`, `templates/public/`, `templates/email/` |

Pages import from `components/ui`, `kit` and `charts`, never from `panelo/` itself. Never write a colour in a page: use
the named ones (`text-muted-foreground`, `bg-card`, `text-success`, `bg-brand`, `bg-tone-violet-bg`). The names are
Panelo's, so a part copied from there fits without changes. A business's own website (`templates/sites/`) keeps the
theme and colour the business chose.

Which of their pages ours come from, for whoever needs the next one:

| Ours | Theirs |
|---|---|
| Home, Analytics | the social and stats dashboards (`dashboard-pages`, `blocks/stats`) |
| Sales, Deals | the deals table with its pipeline (`blocks/tables/four`) |
| Inbox | the admin template's chat (list, conversation, who it is) |
| Posts, Calendar | `blocks/calendars` |
| Audience, a person | `blocks/tables`, `profile-pages/three` |
| Waiting for you | the admin template's notifications |
| Sign in, sign up | `login-pages/two` |

Panelo also sells paid templates ("Pro"). They are not in its public repository and nothing of them may be copied.

## Colour

- **Ink is the main button.** One filled ink button per view, for the thing most people came to do. The rest are white
  with a hairline, or plain words.
- **Indigo (`--brand`) means chosen, on, or how far along.** Links use `--link`. Behind white words use
  `bg-brand-fill`, which is dark enough in both modes.
- **Green, amber and red are for state**, with a dot *and* a word, never the colour alone.
- **Tones** tell things of one kind apart (the steps of a deal keep the same tone everywhere). A tone never means good
  or bad.
- **Charts** use `--chart-1` to `--chart-3`, checked for colour-blind readers on our light and dark surfaces. One
  chart, one scale. The number is written beside the mark, not only in a tooltip. The time before is a grey dashed line.
- **Never fade a block to say "done" or "closed"** (`opacity-60`): it takes the words below what can be read. Use the
  muted colour or the quieter surface.
- Dark is chosen, not flipped: every colour has its own dark value.

## Type

- Inter for everything, 14px, titles 24px semibold with tight tracking, never bold.
- Serif (`font-display`): the greeting on Home, the line beside sign-in, titles of public pages. Nowhere else.
- Small labels (`eyebrow`, 12.5px, muted): group names, table heads, dates over a title. Never a sentence, no capitals.
- Nothing is smaller than 12px (a count in a badge may be 11); fields are 16px on a phone, so it doesn't zoom in.
- A line of reading stays under about 72 letters.

## Space and shape

- Steps of 4px. 16 to 20px inside a card, 16px between cards, 24 to 32px between parts of a page.
- The sheet 16px round, cards 12px, buttons and fields 8px; a thing inside a thing a little less round than its holder.
- A list row is 48px or more, a table head 36px on a tinted strip, a row in the menu 34px.
- One level of card. A box inside a card is a tinted patch (`bg-muted`), not another white card. The one exception is
  the number card, a white card set in a grey tray that holds its small print.

## The menu

It lies on the grey ground; the page beside it is a sheet whose edge stays put while the page scrolls.

1. The business (or "Project X, Desk") on top, with the switch between businesses.
2. Search (`⌘K`) and one main action: **Ask anything** for a client (`⌘J`), **Take the next one** for our employees.
3. Four fixed places for a client: Home, Live, Waiting for you, Everything. This is the "just a cockpit" rule: a new
   area goes behind Everything and search, never into this list. Live is there because the owner asked mainly for it.
4. **Pinned**: what the person starred. It never moves by itself.
5. **Open now**: the area they are in and its tabs as a small tree, only when it isn't pinned.
6. The person, with light and dark, settings and sign out, at the foot.

It folds to icons (remembered per person; pages with a map and the live boards start folded, for the room). On a phone it becomes a bar at the bottom
for clients and a drawer for our employees.

## Work that is seen happening

On 2026-12-28 the owner sent another product's video as the level to reach for showing agents at work. What it does well,
in our own words, and what we took from it (nothing of its words, names or drawings):

1. **One picture of everyone, then one room.** The whole company on one page, and a press opens a department. Ours had
   lists of departments with a status, and no page where the agents themselves were seen.
2. **A face for every agent.** A small sign in its department's colour, always the same one: on the chart, on its cards, in
   its window. Grey has nothing to do, amber waits for a person.
3. **Work as cards that move.** A card is the same thing from "next" to "done" and flies between the columns, so a look
   tells what changed. Ours were lists that changed without a trace.
4. **What needs a person stands out once.** One amber column, one amber count. Nothing else on the page is amber.
5. **The real work in sight.** Small windows with the post, the letter, the conversation itself.
6. **Always there.** How many are at it shows in the menu on every page.
7. **The day as a line.** A row for each, the hours across, a line where the time is now: what is over stands behind it
   in colour, what is planned ahead of it as an outline on hatched ground. Ours had lists of what happened and a calendar of
   meetings, and nothing that showed both on one line.
8. **Home at one glance.** The greeting, the next meeting, and three or four counts to press; then the first thing that
   waits, already open with its words and its yes. Ours made you open a card to read it.
9. **A yes that says what it does.** "Approve and send", never a bare "Approve" when something leaves the house. The words
   sit with the action (`yes` in `spine/policy/actions.py`), so every screen says the same.
10. **The three choices stand on the thing itself.** Wherever something waits for a person (a row, a card, a notice, an
    answer from Ask), its choices are right there: *Review* · *Send to Project X team* · *Always send*. Each is one press,
    with nothing to open, tick or confirm first. The owner's reason: a client pays so that our people do most of it.
    So: what is left in the plan (then the price) stands beside the buttons, "Undo" follows every press, when neither the
    plan nor the balance can pay one press sends it on the day new checks come, and "Send all" stands above a list. "Waiting for a yes" as a word alone is not enough on any screen.
    Use `CardHere` (all three), `HandHere` (sending only), `SendWays` (work without a card) from
    `web/src/components/review.tsx`, and `under` on a `DataTable` for rows. What only the client may do by law or by their
    own sign-in shows no sending; the server decides (`choices` on the card).

What we do differently: our people are on the same chart as the agents, as people, with whether they are at their desk; and
nothing moves unless it is true (`docs/LIVE.md`, "What the words mean"). A yes on Home is there only for a card a yes alone
answers: what pays money, asks to choose or can't be taken back is opened and read first.

## Rules every screen meets

These are the common rules (WCAG 2.2 level AA, and the usual ones for good screens), as we check them:

1. Words are at least 4.5 to 1 against what is behind them; edges and icons that matter 3 to 1.
2. Anything you press is at least 24px, and 40px or more on a phone.
3. Everything works with the keyboard, in a sensible order, with a ring you can see. A list wider than the screen can
   be scrolled with the keys (`ScrollX`).
4. Every field has a name in view (not only a hint inside it), and an error says what to do next to the field.
5. One title per page, headings in order, one main part.
6. The page never scrolls sideways and nothing is cut off at the edge, at 390px or at 1360px. (A phone browser
   widens its own idea of the screen when something sticks out: measure against 390, not `innerWidth`.)
7. The system says what is happening: a loading shape, "Saved", "It didn't go: here is why".
8. A thing that can't be undone, costs money or goes public asks first and says so plainly.
9. The same thing looks and is called the same everywhere: the areas and tabs come from one list
   (`web/src/hubs/registry.ts`).
10. Ask for little: sensible defaults, the rare choices behind "More choices".
11. An empty page says what will be here and offers the first step.
12. A dead link is a page with words, never code (`spine/look.py`, `dead_link`).
13. Motion is short and stops for people who ask their device for less.

## How to check a screen

Look at it light, dark and on a phone, with real-looking data and with none. Run axe on it (contrast, names, order,
target size). Open its sheets, menus and dialogs too: that is where most misses were.

## When something is missing

Look in Panelo first (`components/panelo/README.md` says how to bring a part in), then build it from the shared pieces.
Its blocks show made-up numbers: show ours, or leave that part out. Never fill a gap with an example figure.

## When the owner sends another picture

Write down what is different from this file, change the tokens and the shared pieces first, then look at every page
again. Take the feel and the distances, never a logo, a name or a drawing: they belong to someone else.
