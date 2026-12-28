"""What happens outside: new tools, price changes, rules, news, how fast prices rise, exchange rates.

One shared place, collected once for every business and holding nothing about any of them. Only general words for a
kind of work ("bookkeeping", "logo design") are ever sent to an outside service: never a business's name, its
customers, or its own words for what it sells. What an outside item means for one business is worked out in that
business's own sealed records (`modules/strategy/outside.py`).

- `work.py`: the kinds of work a business can sell, and the words that show it.
- `sources.py`: where we look. Free by default; a new source is one `register(Source(...))`.
- `collect.py`: the jobs that look, keep each thing once and weigh it.
- `figures.py`: prices rising and exchange rates, from public institutions.
- `desk.py`: our own people check what was found, add what they heard, and send it on.
"""
