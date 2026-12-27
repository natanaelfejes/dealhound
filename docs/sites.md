# How each site behaves

Measured on 24 to 26 December 2026 from a home connection in Slovakia. "Browser-like client" means `chrome = True` in the site's file: the request looks like Chrome's (`curl_cffi`).

| Site | Notes |
|---|---|
| Bazoš SK, CZ | API `/api/v1/ads.php` (`limit` 100; with 200 every ad repeats many times; `price_from`, `price_to`, `sort=distance` with coordinates), `ad-detail-2.php`, `ratings.php`. A deleted ad answers 410. Ratings need `phone_id` and `email_id`; with `phone` or `email` the list is always empty. For promoted ads `from` is the time of the promotion. The API reports no total |
| Sbazar | Public JSON API, 100 per page. The largest photo we saw was 606 px |
| Willhaben | JSON in `__NEXT_DATA__`, at most 200 rows per page, `rowsFound` is the total. The long address from the list costs one request, the short one `/iad/object?adId=` only redirects to it. A deleted ad answers 404, an expired one leads to its category with `fromExpiredAdId` in the address. The search is loose and returns other models too. A seller's page shows ratings and other ads; 404 there means no public profile |
| DBA | JSON in the page, about 50 per page, total in `metadata.result_size.match_count`. A deleted ad answers 200 with `meta.isInactive`, a very old one 404. A private seller's profile needs a login, so ratings stay unknown. The fee for safe payment counts as delivery |
| Kleinanzeigen | HTML, 25 per page, at most 50 pages, total in the text. Two versions of the ad page arrive at random, the reader knows both. A deleted ad redirects. It refused us with 403 after 152 requests in ten minutes, so we pause 10 to 15 seconds. Sellers have a badge, not a score; the numbers behind it are our estimate |
| Facebook Marketplace | Browser-like client. The page of a town with a search, without a login: at most 24 ads, no total and no next page. A town it does not know silently becomes San Francisco, so the reader checks where the results are. With zones in `hunt.yaml` only the towns around them are asked: sellers there rarely post, in our test runs 6 of about 3,300 ads offered it. An empty ad page does not mean sold |
| Alza SK, CZ | Browser-like client; a plain one gets 403. The address cannot limit price or condition, our program does |
| Heureka SK, CZ | Browser-like client. The price is the lowest among shops, not one offer. It ignores a price range in the address, so accessories may fill the first page; a more exact word helps |
| Allegro SK, CZ | Browser-like client, offers are JSON in the page. For new goods it mostly does not state the condition. A second page after 22 s got 403, so the pause is 60 to 90 s |
| Amazon.de, Amazon Resale | Browser-like client, unreliable. A refusal comes as 202 with an AWS WAF header, or as 200 with `bm-verify`; both count as a refusal. The front page is read first for cookies, and only there is a 202 accepted |
| Zboží.cz | Browser-like client, JSON, the lowest price among shops. Faster requests get 429, so the pause is 12 to 15 s. A general word lands on a category without offers: use a more exact name |
| Geizhals.at | Plain client. The lowest price, without the shop or the warranty |
| GulogGratis | Ignores the search word, so it is left out |
| Idealo, PriceRunner.dk, eBay.de | Refused a plain client; not tried with a browser-like one |

After the last page Willhaben and DBA return an empty page with the total. We have not tested this on Kleinanzeigen.

**Terms.** Willhaben, DBA and Kleinanzeigen forbid automated reading, Bazoš allows its API only with consent. We have not read the terms of the others.
