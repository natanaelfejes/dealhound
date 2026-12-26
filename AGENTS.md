# Working on dealhound

A Python command line program (`deals`) that finds the best value in classifieds and shops, and the skill that tells an agent how to use it (`skills/dealhound/`).

- Test: `uv run pytest -q`. Tests must not use the network.
- A new site is one file in `dealhound/providers/` (guide: `skills/dealhound/adding-a-site.md`); the program picks it up on its own. Add saved pages and a test, including a deleted ad. Status 200 does not prove that an ad is alive.
- Rules for one product go into `hunt.yaml` or `dealhound/checklists/`, never into the code.
- 401, 403, 429 or a challenge is `Blocked`, never "nothing found". The site then rests, between runs too, longer each time. A site that refuses a plain client gets `chrome = True`.
- Compare prices in their own currency. EUR is only for ranking.
- The program never overwrites the agent's verdict.
- Never commit seller data. Saved pages must be anonymised.
- "New" means different from the `told_*` columns (what the user saw last), not from the last run.
- Data that changes without code lives in `dealhound/rules/`: `terms.yaml` (words), `warranty.yaml` (legal warranties), `shops.yaml` (shops and their search addresses), `facebook.yaml` (towns).
- A provider returns a `Page` with the total the site reports. When it reports none, the total is `None` and is never computed.
- The tool is free: no paid services. A proxy is optional (`DEALS_PROXY`, `DEALS_PROXY_<SITE>`) and its password must not appear in output, errors or the database.
- How each site behaves: `docs/sites.md`.
- The skill quotes the program's output word for word. Change both together.
