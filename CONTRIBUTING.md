# Contributing

The most useful contributions are a repaired site, a new site, or a checklist for goods you know well.

## Set up

```
git clone https://github.com/natanaelfejes/dealhound && cd dealhound
uv run pytest -q
uv run deals sites
```

The tests ask no site; a few talk to a server they start on your own computer. Your hunts are stored in `~/.dealhound`; set `DEALS_HOME` to another folder while you experiment.

## From an idea to a merged change

1. For something small, open a pull request straight away. For a new command, a new dependency or a change of the ranking, open an issue first, so you don't build something we can't take.
2. Fork the repository, make a branch, and keep one subject per pull request.
3. The tests run on Linux, macOS and Windows. On your first pull request the maintainer has to start them.
4. `main` is protected: every change, the maintainer's own included, goes through a pull request with green tests and lands as one commit.

AI-written code is fine. Read it before you send it and be ready to answer questions about it. Be decent to each other: [code of conduct](CODE_OF_CONDUCT.md).

## Add a site

Follow [adding-a-site.md](skills/dealhound/adding-a-site.md) and get it working as your own file first. To include it for everyone:

1. Move the file to `dealhound/providers/`. The program finds it by itself.
2. Add a test with saved pages: a search, an ad, a deleted ad, a refusal, and a search with no results. **Replace names, phone numbers, addresses, ad numbers and photos with invented ones.**
3. In the pull request, include the output of `deals check --site <name>` from your own connection, the date, and what the site's terms say about automated reading.

We don't accept sites that need a login, a solved captcha or a paid service.

## Fix a site

`deals check --site <name>` says what the program can no longer read. Open an issue with its output, or fix the site's file in `dealhound/providers/`.

## Add a checklist

A checklist is one Markdown file in `dealhound/checklists/`. Follow the existing ones: what to look for in the text, on the photos and at pickup. The numbers under `value` are estimates, so say where yours come from.

## Code

- Every fix comes with a test that fails without it.
- Rules for one product belong in a checklist or `hunt.yaml`, not in the code.
- When a site refuses, raise `Blocked`. Never report it as "nothing found".
- What a site does not say stays unknown.
- The program never overwrites the agent's verdict.
- Explain any new dependency in the pull request.

[AGENTS.md](AGENTS.md) has more detail for people and agents who work on the code. By opening a pull request you agree to license your work under the [MIT licence](LICENSE).
