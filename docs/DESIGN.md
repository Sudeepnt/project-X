# How Project X looks, and the rules that keep it so

The owner chose the direction on 2026-12-27 from pictures of side panels they liked, and said more may come. This file
is what we took from them, and the general rules for good screens we hold ourselves to. A new screen follows it; a new
picture changes this file and the few shared pieces below, not a hundred pages.

## The look in one paragraph

Warm paper with white sheets on it. Ink (almost black) for the words and for the one main button. Colour only says
something: good, look here, wrong, or a line in a chart. Small capitals in a typewriter face for labels and dates, big
tight numbers, a bookish serif for names and welcomes. Thin icons, hairlines instead of boxes in boxes, soft corners,
lots of room. The side panel floats on the paper with the business's name on top and the person at its foot.

## Where it lives

| What | File |
|---|---|
| Colours, type, corners, shadows (light and dark) | `web/src/styles.css` |
| Buttons, fields, sheets, tables, empty states | `web/src/components/ui/index.tsx` |
| Small shared parts (tabs, numbers, lists, meters) | `web/src/components/kit.tsx` |
| Charts | `web/src/components/charts/index.tsx` |
| The side panel, for clients and for our employees | `web/src/components/layout/side.tsx` |
| Pages people without an account open | `web/src/components/public.tsx`, `halftone.tsx` |
| Pages and emails the server makes | `backend/src/projectx/spine/look.py`, `templates/public/`, `templates/email/` |

Never write a colour in a page: use the named ones (`text-muted`, `bg-surface`, `text-good`). A business's own website
(`templates/sites/`) keeps the theme and colour the business chose.

## Colour

- **Ink is the only colour you press.** One filled ink button per view, for the thing most people came to do. The rest
  are white with a hairline, or plain words.
- **Green, amber and red are for state**, always as a dot *and* a word, never the colour alone.
- **Charts** use `--series-1` to `--series-3`, checked for colour-blind readers on our light and dark surfaces. One
  chart, one scale. The number is written beside the mark, not only in a tooltip.
- **Never fade a block to say "done" or "closed"** (`opacity-60`): it takes the words below what can be read. Use the
  muted colour or the quieter surface.
- Dark is chosen, not flipped: every colour has its own dark value.

## Type

- Serif (`font-display`): the name of the business, the greeting on Home, sign-in, public pages. Not in tables or
  forms, and not for page titles inside the app.
- Sans (Inter): everything else. Titles are semibold with tight tracking, never bold.
- Small capitals (`caps`): labels over numbers, table heads, group names, dates over a title. Never a sentence.
- Nothing is smaller than 12px; what people read is 14px or more; fields are 16px on a phone, so it doesn't zoom in.
- A line of reading stays under about 72 letters.

## Space and shape

- Steps of 4px. 20 to 24px inside a card, 12 to 16px between cards, 24 to 32px between parts of a page.
- Cards 16px round, sheets and dialogs 20 to 22px, fields and buttons 11 to 13px, a thing inside a thing a little less
  round than what holds it.
- One level of card. A box inside a card is a tinted patch (`bg-fill-2`), not another white card.

## The side panel

1. The business (or "Project X, Desk") on top, with the switch between businesses.
2. Search (`⌘K`) and one main action: **Ask anything** for a client (`⌘J`), **Take the next one** for our employees.
3. Three fixed places for a client: Home, Waiting for you, Everything. This is the "just a cockpit" rule: a new area
   goes behind Everything and search, never into this list.
4. **Pinned**: what the person starred. It never moves by itself.
5. **Open now**: the area they are in and its tabs as a small tree, only when it isn't pinned.
6. The person, with light and dark, settings and sign out, at the foot.

It folds to icons (remembered per person; pages with a map start folded). On a phone it becomes a bar at the bottom
for clients and a drawer for our employees.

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

## When the owner sends another picture

Write down what is different from this file, change the tokens and the shared pieces first, then look at every page
again. Take the feel and the distances, never a logo, a name or a drawing: they belong to someone else.
