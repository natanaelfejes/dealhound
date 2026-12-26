# Security

**Report vulnerabilities privately:** open the Security tab on GitHub and choose "Report a vulnerability". Please don't open a public issue. Only the latest version gets fixes.

## What the program protects against

Everything it reads was written by strangers.

- **Instructions for the AI hidden in an ad.** Ad texts are printed on lines starting with `|` and titles in quotes, without control characters. Short facts, warnings and places taken from an ad (up to 40 characters) stand outside those lines. The skill tells the agent to treat them as data. This lowers the risk but does not remove it, so don't let an agent that reads ads pay or send messages without asking you.
- **Requests to other hosts.** Each site has a list of allowed hosts. The program uses https only and stops at a redirect to any other host.
- **Large or malformed files.** Pages and photos have size limits, and photos are re-encoded before anyone opens them.
- **Scripts in reports.** Ad texts are escaped in the HTML report.

## What it does not protect against

- A file in `~/.dealhound/sites/` is code and runs with your rights. Add only files you have read.
- An agent misled by an ad can still use the program: change a hunt's settings (the MCP server keeps every older version beside the new one), write a wrong verdict or a false offer. An agent with a terminal can also run `deals forget <hunt> --yes`, and anything else your terminal allows.
- The MCP server runs with your rights. It can start `deals` commands, change `hunt.yaml` and `market_brief.md`, read photos and delete a hunt. It writes only inside the data folder. Deletion has its own tool. If the app supports it, the server asks you directly. Otherwise the first call only shows what would go and the second one deletes; between them it relies on the agent to ask you, so let your app confirm tool calls.
- The data folder is not encrypted.
- A proxy password in `DEALS_PROXY` is kept out of the output and the database, but anyone who can read your environment can read it.
