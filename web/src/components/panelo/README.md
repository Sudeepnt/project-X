# Panelo UI, in our repository

The building blocks under every screen: [Panelo UI](https://github.com/raycanvas-ai/paneloui) by Raycanvas, MIT
licence (`LICENSE`), copied from commit `c6a95e1` (25 December 2026). Panelo means its source to be copied and changed.

- `base/`: behaviour only (focus, keys, closing), on [Base UI](https://base-ui.com).
- `ui/`: the same parts with Panelo's looks.
- `hooks/`, `lib/`: what those two need.

Whole pages (their Home, Analytics, deals, inbox and sign-in templates) were rebuilt in our own pages with our data; the
list is in `docs/DESIGN.md`.

Pages do not import from here. They use `components/ui`, `components/kit` and `components/charts`, which are built on it,
so a change of library stays in one place.

## What we changed

1. **Base UI edition, not UI SDK.** Panelo ships both; UI SDK is still a beta. The imports are the only difference, as
   in Panelo's own registry script (`@ui-sdk/react/x` becomes `components/panelo/base/x`).
2. **Popups go to the end of the page** instead of beside their trigger (the note in `base/`).
3. `cn` is ours (`@/lib/cn`); `Badge` lost `asChild`, which nothing used.
4. Colours keep Panelo's names; the values are in `styles.css`, a step darker where theirs fall under 4.5 to 1.

## To add or update a part

Copy the file, turn `@ui-sdk/react/x` into `@/components/panelo/base/x` and `@/components/panelo/lib/utils` into
`@/lib/cn`, then `npx biome check --write src/components/panelo`. The linter leaves this folder alone (it is someone
else's code); the type checker does not. Panelo's paid parts ("Pro") are not in their repository and must not be copied.
