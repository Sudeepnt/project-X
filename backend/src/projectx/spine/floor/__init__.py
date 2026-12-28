"""The floor: who is at work for a business right now, and on what.

Everybody who works for a business is on it: its departments, the agents in each, the people of the business itself,
and the Project X people who look after it. Nothing here is stored and nothing is made up. The floor is read, each
time, from the records other parts keep: background jobs, model calls, the ledger, decision cards, help items, and
what each department says it has going on (`Module.at_work`).

- `agents`: which agent an event, a job or a model call belongs to, and the few words that say what it does.
- `board`: the whole floor, and one department's board (next, working, with Project X, needs you, done).
- `people`: the people: ours at work for the business, and the business's own.
- `api`: the business's own view. `desk`: the same for our people, without names of customers or words of messages.
"""
