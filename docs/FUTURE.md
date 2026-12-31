# Built for what comes next

What could change in the next five years, what the product already does about it, and what we chose to leave until
there is a sign it is needed. The aim: anything on this list arriving is an addition, not a rewrite.

## If this happens, this is where it goes

| What comes | What is ready | What you add |
|---|---|---|
| A department nobody planned | A module plugs in by itself; its screen is a folder | `modules/<name>/`, `web/src/hubs/<id>/` |
| A page for customers or partners | Pages are found by folder | `web/src/publicpages/<id>/` |
| A screen library is dropped or replaced | Screens use only our own parts (`components/kit`, `components/ui`, `lib/nav`) | Change those few files |
| A new AI model or company | One gateway; providers are one map | A builder in `gateway/providers.py`, its price in `PX_LLM_PRICES` |
| AI prices jump, or a model is withdrawn | Each kind of work has a rung with fallbacks, a daily limit per business and a known price | Change the setting |
| An everyday tool everyone suddenly needs (a new file type, a new converter) | One list of functions; the page draws each form itself and the AI is told (`docs/TOOLBOX.md`) | One function in `spine/toolbox/tools/` |
| A faster engine, or Rust instead of Python, for work that costs too much machine | A function is its key, version and inputs; what runs behind it is a separate process with a small contract | Swap the engine; nothing that calls it changes |
| A company works with something we have no table for | Its own part of the map: things, details, links, actions, with versions (`docs/ONTOLOGY.md`) | Nothing in code: add it in the map editor |
| Clients want their own programs on their data | The business as typed objects, links, actions and functions (`docs/ONTOLOGY.md`) | Nothing; a new table shows up by itself |
| Models call tools through a new protocol | Functions are already a name, a description and a JSON Schema, the shape model APIs and MCP take | An adapter |
| A tool comes out that does what a client sells | Found, weighed and told with their own figures (`spine/world/`) | A source or a kind of work: one entry |
| A new country or tax | Rules are data and adapters, never typed into a screen | A rule set, a tax adapter |
| A new way to pay, post or message | Each sits behind an interface with a registry | One adapter file |
| A law asks who agreed to what | Every visitor and contact carries consent by purpose, where it came from and when | A new purpose |
| "Forget me" and "send me my data" | `spine/erasure.py` lists every table that points at a person; a test fails if one is missed | One line |
| A law limits how long records may be kept | `spine/retention.py` is the one list; a test fails if a growing table is not in it | Change the days |
| The main secret leaks | A key per use; old ones still open what they signed | `PX_SECRET_KEYS_OLD` |
| Clients ask to let an accountant into the money only | Members can be limited to departments, closed by default; a tab that reads another department says so (`area`, `minRole` in `meta.ts`) | Nothing |
| More things only the owner should see | An action marked `pay=True` is seen and answered by the owner and admins only | One word on the action |
| Pricing changes, or one client gets a special deal | One function says what a business has (`entitlements`) | Terms on that business |
| Ten times the clients | Work is one small job per business; clean-ups run in batches; the record is checked from a mark | More workers |
| A big table must change while people work | Migrations give up in seconds instead of blocking; a test refuses risky ones | Nothing |
| An outside company retires the interface we use | The health check says so 90 days before | Move to the new version |
| Something of ours breaks at night | `/healthz/deep` for an outside monitor, one mail to our staff, a staff page | `PX_OPS_EMAIL` |
| Notices move to a new channel or screen | A notice names the record it is about, not only a link | A sender |
| People live on their phones | Installable; says "something needs your yes" without any content passing through | Nothing |
| Other languages | Whole sentences, spacing that works right to left, dates and money in one place | The translations |

## AI and agents

- **Customers will send agents to buy.** A client's site is readable by machines (`robots.txt`, `sitemap.xml`,
  `llms.txt`, structured data, one list of offers), and businesses already talk through signed mandates in the village.
- **Text from outside will try to give orders.** Anything from a page, a mail, a visitor or a tool reaches a model
  as fenced data. A model can only propose; the policy engine and a person decide.
- **The law will ask for more labels and more human checks.** What AI wrote says so (`spine/ai_label.py`); no model
  output decides hiring, firing, pay, credit or one person's price; every step is on the record with who said yes.
- **Models will be able to do more on their own.** How much an action may do alone is a level per action that is
  earned and can be lost, not code. Money out, contracts and firing stay with a person whatever the level.
- **A model gets worse without notice.** Work is measured by what people approve; a kind of work falls back to
  asking when its record slips.
- **Everyone will have the same models.** What stays ours is what the business learned: approved work, lessons and
  outcomes, kept in our own tables and exportable, never only inside a provider.

## Left for later, and the sign that it is time

- The screens in other languages: the first paying client who needs it.
- Two currencies inside one business's books: the first client who invoices in two.
- E-invoicing with a tax office: only when the owner asks; the place for it is a country adapter.
- An account above businesses (agency, franchise): the first agency.
- A ready-made piece of the map made from one business's own (its shape, never its records) and offered to others: when three
  companies of one trade ended up with nearly the same map.
- More than one region at once: the first client whose law asks for it. Nothing reads another business's tables now.
- Signing in with a phone code or a passkey: when clients without email appear.

## Rules that keep it true

Screens: `web/src/hubs/types.ts` and the parts in `web/src/components/kit.tsx`. Backend: a new table with a
business's data has row-level security, a line in the retention list and, if it points at a person, one in the
erasure list; a new address belongs to a department in `spine/tenancy/areas.py`; stored free-form data carries a
version; lists are cut with a cursor; work longer than a second or two is a job. Tests hold all of these:
`tests/test_built_to_last.py`, `tests/test_members_terms_and_health.py`.
