# Checking ads, shops and sellers

## What the ⚑ warnings mean
Close one with `--confirm` once it is settled: `variant`, `place`, `ask`, `copy`.

| Warning | What to do |
|---|---|
| `not stated: …`, `model only in the text` | Read the text and photos. Right variant: `--confirm variant`. “about a swap”: the seller may only want that model; then reject. |
| `ask about: …` | A question from the checklist. `--confirm ask` closes all of them, so only when all are answered. |
| `the text mentions: …`, `damage word in the title: …` | Read it whole: often a fault, often “no damage”. |
| `maybe wanted, not for sale` | Mostly somebody who buys. |
| `place unknown, check it: …` | The site gave no coordinates. Compare the town with the zones before downloading photos: inside `deals verdict <slug> <id> new --confirm place`, outside `rejected`. |
| `mentions a warranty, check how long` | A claim, not proof. It counts only after you saw the document and wrote `--warranty` and `--warranty-source`. |
| `maybe the same ad as …` | Compare text, photos, numbers and place. The same item: the dearer one, or the poorer one at the same price, gets `duplicate --of <id that stays>`. Another item: `--confirm copy` on each ad that asks. Undecided: leave the question and tell the user. “(your verdict: scam)” behind an id: if it is that ad in a new coat, give it the same verdict. |
| `same ad also at: …` | Already joined: whole text, title and price match. If photos show two items, give the user both addresses. |
| `not checked, read it: …` | The program could not check this ad. Read its text yourself against hunt.yaml. The mark stays, and the price stays out of the market median. |
| `maybe a misspelled name, check: …` | The title is one letter away from what you look for. The right thing: `--confirm variant`. Something else: `rejected`. |
| `copy returned: …` | The ad you kept is gone, dearer or no longer fits. Judge this one as new. If it is only cheaper, swap the two: `deals verdict <slug> <dearer> duplicate --of <cheaper>`. |

`JUST PAST THE ZONE` are ads that only the distance speaks against, at most 30 km. Show good ones to the user with the kilometres; after their yes: `candidate --confirm place`. `WITHOUT A PRICE`: prepare a question about the price.

An ad with an open question never pushes out one without it, but may stand higher: name the question with it.

## Shops
`deals shops <slug>` lists what is checked within 48 hours and what is not. Open at most three product pages in one audit, or six when the user wants no used goods; the rest are links for the user.
- “an agent may try it”: find the product page with a web search and open it. If the page does not load for you, or a captcha appears, stop there and give the user the link. “open it by hand”: give the user the link.
- Prices the program read itself are leads from the first page of results, listed as CHECK. Find the live offer and save it. For a common word (“washing machine”) comparers give no offers: pick two or three models and look for those. Look also for a newer or cheaper model that is the better buy.
- Save an offer:
  ```
  deals offer <slug> --url '…' --title '…' --price 429 --currency EUR --market sk --condition refurb
    --shipping 0 --warranty 24 --warranty-source 'shop terms' --return-days 14 --verified --note '…'
  ```
  `--verified` only if you saw price and availability on the live page and looked for delivery and warranty there; a search result is not enough. It lasts 48 hours, and without it the offer stays out of the ranking. Read the whole configuration: the cheap variant is often another one.
- No warranty stated: leave `--warranty` out. The program fills in the legal minimum of the seller's country; say that this is the law for purchases from a business, not a promise of the shop.
- Nothing suitable there: `deals shops <slug> --done 'refurbed.sk' --note 'nothing suitable'`, also with the address of a shop not on the list. Never mark a shop you did not see.

## Seller
1. `deals seller <slug> <id>…` (at most 10 finalists) fetches their other ads; `deals show <slug> <id>` prints them with account age and ratings. Not every site shows everything: DBA gives visitors no ratings, Kleinanzeigen a badge without a number of ratings, Sbazar no ratings, Facebook nothing. Write “unknown” for what is missing.
2. Look for many similar items (maybe a dealer without warranty), a new account, a price far below the others, the same photos elsewhere, pressure to pay ahead or outside the site. One sign is not proof.
3. The legal warranty does not cover a private sale. What is left of a maker's or shop's warranty must be on the receipt, and its transfer is not certain.
4. Questions for the user to send: the receipt with date and name on it, whether the item is paid off, the reason for selling, trying it in person, delivery to the user's country and its price. Never recommend a deposit or payment ahead.

## An ad the user found
- A link from a classifieds site in `deals sites`: `deals link <slug> '<address>'`, then `deals run <slug> --details`. No hunt yet: start one with `--max` above the price and the site's country.
- Any other place, or a Facebook link the program cannot read: ask the user for model, condition, receipt and place, then
  `deals offer <slug> --channel private --url '…' --title '…' --price 540 --currency EUR --market sk --condition used --place 'Trnava' --note '…'`.
  Without `--channel private` it would get a shop's risk and warranty. Add `--verified` when the user confirms the ad is live today.
