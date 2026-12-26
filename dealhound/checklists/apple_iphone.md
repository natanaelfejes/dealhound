---
facts:
  battery_pct: '\bbat\w{0,12}[^\n\d]{0,30}(\d{2,3})\s*%|(\d{2,3})\s*%[^\n\d]{0,12}(?:bat|akku|kapaz)|\bakku[^\n\d]{0,30}(\d{2,3})\s*%'
  storage_gb: '(\d{3})\s*gb'
  cycles: '(\d{2,4})\s*(?:cykl|zyklen|cycles)'
ask:  # a hit adds the warning “ask about: …”; settle it with `--confirm ask`
  carrier lock: '(?<!frei von )\b((sim|net)[- ]?lock(u|om|em|s|ed|ovan\w*)?|netzbindung|netzsperre)\b(?!\W*((je|ist|is|uz) ){0,2}(frei|free|werksoffen|offen|kein|nein|no\b|none\b|nema\b|odstranen|odblokovan|unlocked|ziadn|zadn|bez|ohne|entsperrt|(nie|neni|nicht|not)\b(?! ((je|ist|is) )?(odstran|odblok|odemc|unlock|entsperr|zrus|entfern|aufgehob|frei|free|voln|offen|werksoffen|remov|off))))|\bsimlast\b|\bcarrier[- ]?lock(ed)?\b|\b((za)?blokovan\w*|viazan\w*|vazan\w*|locked|gesperrt) (na|pre|pro|auf|to|for) (\w+ )?(o2|orange|telekom|vodafone|4ka|a1|magenta|drei|operator\w*|siet\w*|sit)\b'
  replaced display: '\b(displej\w*|display|bildschirm|lcd|screen|skaerm\w*)\b(?:(?!\b(nie|nebol\w*|nebyl\w*|nikdy|nicht|never|not|ikke|(top|super|ok|perfekt\w*|bezchybn\w*|einwandfrei\w*|makellos\w*) (a|und|and|og|akku|bater\w*|batt\w*)(?! (wurde|bol|byl|was|blev))|(bez|ohne|uden|without) \w+ (a|und|and|og)(?! (wurde|bol|byl|was|blev)))\b)[^.,;\n]){0,30}?\b(ausgetauscht|getauscht|gewechselt|erneuert|ersetzt|replaced|udskiftet|vymenen\w*|menen\w*|neoriginal\w*|nachbau)\b|\b(?<!ako )(?<!jako )(?<!jak )(?<!wie )(vymenen\w*|menen\w*|neoriginal\w*|(aus)?getauschte\w*|neue[srmn]?|novy|new|ny|replaced) +(displej\w*|display|bildschirm|lcd|screen|skaerm)\b(?! ?(foli|schutz|glas|protector))|\b(vymen\w*|menil\w*) +((sa|som|si|se|jsem) +){0,2}(displej\w*|display|lcd)\b(?! (nebol|nebyl))|\bdisplej\w* po vymene\b|\bdispl(ej|ay) (ist )?(nicht|nie je|neni) original\w*|\bsoft oled\b'
  broken Face ID: '\bface[ -]?id\b[^.,;\n]{0,25}?\b(nejde|s[ae] neda|nefung\w*|nefunkcn\w*|(nie je|neni) (plne )?funkcn\w*|(geht|funktioniert|virker) (\w+ )?(nicht|ikke)|(?<!nicht )(defekt\w*|kaputt)|(?<!not )broken|not working)\b|\b(nejde|nefung\w*|nefunkcn\w*|bez|nema|ohne|kein\w*|defekt\w*|no|broken) +((mi|iba|len|pouze|nur) +)?face[ -]?id\b(?! (problem|issue))'
  paid off, or on instalments or a contract: '\b((na|k|z) pausal\w*|(?<!financovanie na )(?<!nakupu na )splatk\w*(?! ((su|uz|jsou) ){0,2}(zaplaten|zaplacen|splaten|splacen|uhraden|uhrazen|vyplaten|vyplacen)\w*\b(?! (iba|len|jen|pouze|do)\b))|splatok|splaca\w*|splaci|nesplaten\w*|(nie je|neni) (este |jeste |uplne |cely |komplet\w* )?spla(ten|cen)\w*|nesplacen\w*|leasing\w*|lizing\w*|ratenzahlung\w* (lauft|noch|offen|bis)|raten (offen|laufen)|vertrag lauft(?! nicht)|nicht abbezahlt|pa afbetaling)\b'
value:
  life_years: {new: 6, open_box: 6, refurb: 4.5, used: 4}
  repair_pct_year: {new: 0.02, open_box: 0.02, refurb: 0.05, used: 0.07}
  resale_pct: {new: 0.45, open_box: 0.44, refurb: 0.38, used: 0.36}
---
# iPhone

The numbers above are estimates. Adjust them in `hunt.yaml` by `market_brief.md`.

**Text**
- Battery below 85 %: put the price of a new one into `--repair` (added to the usual repairs). “100 %” on an older phone: the battery was replaced, ask where.
- Display or back glass that is not original, “serviced”, broken Face ID, carrier lock.
- Receipt and what is left of the warranty: who gives it and until when.
- Capacity and model: Pro and Pro Max.
- Physical SIM: “eSIM only”, a US version, “from the USA” or “no SIM slot” means a phone without a card slot. Unless the user said that is fine, `rejected`; when the text is not clear, ask the seller.

**Photos, round 1**
- Pro has three lenses. The colour fits the model.
- Cracks, dented corners, stains on the display.

**Photos, round 2**
- Settings → General → About: capacity, model number, “Parts and Service History”.
- Battery: capacity and cycles readable on a photo, not only in the text.
- Gaps between display and frame, tint of the display, dust in the lenses.
- Do not copy an IMEI from a photo into the report.

**Site filters** (measured 24 December 2026, only when the list does not fit)
- Willhaben: `ATTRIBUTE_TREE: 2691` (phones), `treeAttributes`: 7218 = 64 GB, 7217 = 128, 7216 = 256, 5007645 = 512 and more. The 256 GB filter left out 12 of 118 ads with 256 GB in the title.
- DBA: `product_category: 2.93.3217.39`, `mobile_model: 7` (iPhone 16, does not tell Pro apart), `mobile_memory_size`: 4 = 128 GB, 5 = 256, 6 = 512, 1318 = 1 TB.
- Kleinanzeigen: `category: handy-telekom/c173`, `attributes`: `handy_telekom.model_s:iphone_16_pro`, `handy_telekom.storage_s:256gb`. The model alone hardly narrows (978 of 983): use a tight price, `price_split` and more pages.

**At pickup:** signed out of iCloud (Find My off), IMEI checked at checkcoverage.apple.com, Face ID, cameras, charging, a call.
