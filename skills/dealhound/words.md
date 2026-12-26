# Words and settings of a hunt

These settings are in `hunt.yaml` in the hunt's folder. A change of `require` and `reject` works at the next `deals list`, without asking any site; only new `queries` need another run.

## Queries
- Give **every name people use, and always the shortest one alone.** A site looks for all words of a query at once, so a longer query only narrows: “apple macbook air m2” does not find the ad “Macbook M2”; `macbook m2` does. When only the brand and the kind of thing matter (a Makita drill), join the brand with each word people use for the thing, in the language of the country, and with its usual mark (`makita 18v`). Leave out a longer query that contains a whole shorter one, unless the shorter one brings mostly other things: `pixel 8` instead of `pixel`, never the number alone.
- A model with a number also with a space: `macbook m 2`. Write accents as people do, and the maker's own spelling too: for Bazoš, Sbazar and DBA “fēnix” and “fenix” are two words, for Willhaben one. The run tells you other spellings it saw. Two spellings with the same total on a site return the same ads: keep one there.
- If the maker's name with the model number is enough to name the thing, add that as well (`garmin 7x`): it finds titles where the series is missing or misspelled.
- Size, capacity and features do not belong here; use `reject` and `expect`.
- **Several countries need words in each language.** A brand and model work everywhere, a common word does not:
  ```yaml
  queries: {sk: [práčka bosch], cz: [pračka bosch], at: [waschmaschine bosch], dk: [vaskemaskine bosch]}
  require: [bosch]
  ```

## Require, reject, expect
Regular expressions, matched on the title in small letters without accents (`ü` is `u`, `ø` is `o`, `å` is `a`, `ß` stays).
- `require` must be in the title; an ad that has it only in the text is kept with a warning, and so is a name one letter off a search word. Only what the item cannot be without: brand or model, not its kind (“Dyson V11 Absolute” never says it is a vacuum cleaner). Several entries must all match; for “one or the other” write `makita|dewalt`. If a thing has many names, leave `require` out.
- `reject` must not be there: the wrong variant (`128\s*gb`), parts sold alone, items for parts. What also appears in titles of complete items is bound to the start: `^balls`. A lot (“mini and classic, two backpacks”) falls with the rejected word too, so look for lots among the rejected. A fault word does not belong here: a word for “leaks” also throws out “does not leak”. You will see it in the text.
- `expect` only marks an ad that does not state it: the right variant.
- Between words write `\W*` (`16\W*pro` also finds “16/Pro”) and allow both orders: `18\W*pro|pro\W*18`. Close a short word with `\b`: `pro` also sits in “**pro**dám”.
- If the model name also belongs to other products of the brand (Artisan is a mixer, a toaster and a kettle), reject those by name.
- The program rejects by title, price, place and the site's own fields only. What a text means is your judgement.

Look at every sample under REJECTED BY YOUR WORDS. A good one is there: loosen the word. Something else passed: add a word to `reject`. A country finds nothing: change its word in `queries`.

## Other settings
- `budget_eur.min`: just above the price of accessories. When buying an accessory itself: `exclude_groups: [broken, wanted]`.
- `value`: things that outlive electronics need their own estimates, e.g. `{horizon_years: 6, life_years: {new: 12, used: 7}}` (otherwise 3 years of use, 6 new, 4 used). For something that does not fit a parcel set `shipping_eur` to the real delivery price; 20 € stands in otherwise.
- `--pickup-only` (`allow_shipping_private: false`): from classifieds only pickup inside a zone. Suggest it for expensive or bulky things. It needs a zone, and ads from a country outside all zones are filtered out: say so. When the user says distance does not matter or arranges the transport, set `zones: []`: otherwise a good ad without delivery is only counted as “farther”.
- `value.drive_eur_km` (0.25): what a kilometre by car costs the user. An ad outside the zones comes under WORTH THE DRIVE when it stays at least 20 % below the usual price after the drive there and back. Ask for the real cost when the user would travel, or set it high when they would not.
- `home`: where the user lives. Protected payment on a site of another country does not lower the risk until you confirm that it covers their address.
- `skip`: sites not to ask. `max_pages` 6 (at most 50), `max_requests` per site and run: 90 for the search, then as many texts as the limits allow. Across all runs a site gets at most 150 requests an hour and 300 a day. At the hourly limit `deals run <slug> --details --wait` goes on by itself, at the daily one the run says when to come back. Change the limit, the pauses or the rest after a refusal only when the user asks for it, with the settings in [install.md](https://github.com/natanaelfejes/dealhound/blob/main/docs/install.md#request-limits), and tell them the site may block their address.

## Large results
When “seen X of Y” falls short, go in this order and stop at the first step that is enough:
1. If the list holds mostly other things, a more exact query.
2. Raise `max_pages` to the total of the longest query divided by the page size: Willhaben 200, Bazoš and Sbazar 100, DBA 50, Kleinanzeigen 25. For a site that gives no total, raise it until the run stops saying that the list goes on. It holds for all sites, and all pages of a run must fit into its 90 search requests (`--wait` does not raise that): for more set `max_requests`.
3. `price_split: true` (one run: `--price-split`): up to 8 price bands, each with its own page limit. Bazoš cannot use it, it reports no total. On Facebook only this and more words help.
4. `portal_filters`, mainly for Kleinanzeigen. Sellers often leave the site's fields empty, so a filter loses good ads: the run measures it on one page without the filter (“the site filter left out N”). Tell the user that number. A filter must not be narrower than the hunt. Read the codes from the address the site shows after a click on its filter.
   ```yaml
   portal_filters:
     kleinanzeigen: {category: handy-telekom/c173, attributes: ["handy_telekom.model_s:iphone_16_pro"]}
   ```
