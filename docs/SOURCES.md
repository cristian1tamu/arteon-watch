# Source coverage and live validation

Live retrieval testing began on **November 28, 2026 (America/Chicago)**; stored evidence uses UTC. Search-index snippets were used only to locate URLs. Their prices and claimed availability were **not** imported as live observations.

## What was verified

The Python engine retrieved actual dealer pages, parsed their VIN-scoped structured data, and successfully deduplicated shared inventory. The initial full run recorded seven distinct listed VINs from 11 successful observations. Prices below are dated test results, not promises of current availability; see the database/dashboard for the latest.

| Dealer | VIN | Advertised USD price | Miles | Result |
|---|---|---:|---:|---|
| Tom Wood Volkswagen | WVWTR7AN5PE016424 | $35,960 | 18,696 | Priority; VW CPO advertised; Stone/Raven interior |
| Chapman Volkswagen Scottsdale | WVWTR7AN7PE011533 | $29,809 | 43,870 | Priority; VW CPO advertised |
| Chapman BMW Chandler | WVWTR7AN8PE011623 | $28,519 | 47,619 | Meets Premium limits; Mistral Gray/Raven interior |
| Luther Park Place | WVWTR7AN2PE014856 | $32,348 | 54,579 | Over Premium mileage limit |
| Hendrick GMC | WVWAR7AN0PE001501 | $30,516 | 37,033 | Over regular SEL price limit |
| Volkswagen Thousand Oaks | WVWAR7AN3NE009511 | $26,117 | 40,614 | Over regular SEL limits |
| Bayside Volkswagen | WVWSR7AN2PE011886 | $20,174 | 85,098 | Required trim/drivetrain evidence missing; does not qualify |

Priority listing URLs:

- [Tom Wood Volkswagen](https://www.tomwoodvolkswagen.com/used/Volkswagen/2023-Volkswagen-Arteon-For-Sale-in-Indianapolis-IN-e740efd5ac185be1f0e61ab7e35f5b30.htm)
- [Chapman Volkswagen Scottsdale](https://www.chapmanvw.com/detail/cpo/2023/Volkswagen/Arteon/2261343A/CAV)
- [Chapman's published machine-readable inventory](https://www.chapman-vw.com/llm/inventory/)

Tom Wood's page advertises both a base price and a final structured price. The monitor stores the advertised structured price, $35,960 at first observation; it does not arbitrarily substitute the lower $35,700 figure. Fee treatment must be checked against the buyer's order. The page also contains **generic model-owner reviews describing repairs**. Those reviews were deliberately excluded from VIN-specific service analysis.

## Sources that cannot be relied upon

| Source | Observed limitation / handling |
|---|---|
| Reading VW older detail link | HTTP 410 at initial check; no live facts inferred from search results. Sitemap discovery remains configured. |
| VW Lenox older detail link | HTTP 410; sitemap also exposed general model content without usable VIN data. Marked incomplete/unrecognized, not sold. |
| AutoNation Honda Miami Lakes older detail link | HTTP 410. No search-snippet price imported. |
| Winn VW / Timmons VW LLM inventory | Direct probes encountered access errors or returned content without recognized inventory structure. Kept visible as unhealthy sources; no bypass. |
| Hendrick national group sitemap | Public sitemap could be retrieved, but the initial pass yielded no parseable target listings. This does not prove the group has no Arteons. Its individual Columbia dealer page did work. |
| Cars.com | [Terms prohibit automated collection](https://www.cars.com/about/terms/); robots also restrict shopping-result and vehicle-detail paths. Disabled. |
| Kelley Blue Book | [Terms prohibit systematic automated extraction](https://www.kbb.com/company/terms-of-service/). Manual valuation link/local reference only; no scraping or paid API. |
| Flow Volvo Greensboro conditional VIN | The indexed detail URL returned HTTP 410 during live checks. The conditional record remains excluded with unknown price; an indexed $33,798 price was not imported as current. |
| CARFAX | No authorized free full-history feed configured. Full service records and warranty dates are unavailable; not reconstructed from generic clean-history claims. |
| CarGurus, Edmunds, Capital One, search snippets | Discovery/research references only, not configured automated feeds. No completeness or freshness guarantee; not a substitute for successful dealer retrieval. |

## Scope and permission limits

Configured dealer sources span multiple US regions; there is no distance/ZIP filter. This is a **partial nationwide dealer watchlist**, not all 50 states or all dealerships. Comprehensive automated nationwide discovery was not established using a free permitted feed. The dashboard always states this limitation and shows the exact healthy sources and states.

Only public HTTPS dealer pages, published inventory microdata and sitemaps are monitored. Requests identify `ArteonWatch`, enforce robots rules (including wildcard restrictions), honor crawl delays, and stop on access failures. No authenticated/private API, cookies, stealth browser, residential proxy, CAPTCHA-solving service, or paid data provider is used. A site can change policy; remove/disable it if permission changes. Storing normalized factual vehicle observations does not assert a license to reproduce dealership marketing copy or photography; full pages and photographs are not published.

The conditional HVAC VIN has a dedicated Flow Volvo Greensboro detail source, so a future observed price of $27,000 or less can be reconsidered automatically. Its repair concern remains explicitly user-reported, not a retrieved repair invoice.

## Validation limits

The automated suite covers parser regression from reduced real priority-listing data; deduplication; per-source price changes; missing prices; failed/removed/reappearing listings; missing inventory; wrong-VIN redirects; CPO scoping; exclusions; public-URL/robots checks; dashboard selection; HTML escaping; and Texas tax math. All 39 tests also passed on a real GitHub-hosted Actions runner.

The first successful Actions monitoring job retrieved five observations, committed the database, and uploaded a Pages artifact. **Runner access differs from this development environment:** Tom Wood's primary site, several Dealer.com/Dealer Inspire sites, and the Hendrick group sitemap returned HTTP 403 for robots verification on the GitHub runner. The engine stopped those requests and preserved their earlier observations as stale. Chapman Volkswagen, Chapman BMW and Bayside remained retrievable. Source health records report the most recent runner result. Do not equate a working local check with reliable hourly availability.

A subsequent real Actions run also successfully retrieved the [Tom Wood Honda group listing for the priority VIN](https://www.tomwoodhonda.com/viewdetails/cpo/wvwtr7an5pe016424/2023-volkswagen-arteon-4dr-car), bringing that run to six observations. Its $36,700 advertised price is a separately attributed source observation, not a price increase from the $35,960 primary-site observation. Its structured data did not establish drivetrain, VW certification, or physical selling location, so those fields remain unknown in that current snapshot. The older primary-site details remain available in source evidence. Both priority VINs therefore have a working hourly source as of this test, with the primary Tom Wood site still blocked on Actions.

The local managed preview relay failed, so browser QA used the successfully deployed public GitHub Pages site. Verified the rendered desktop layout, live VIN data, two-vehicle comparison, separate source price histories, search, price sorting, excluded-record view, the listing-to-Texas-calculator action, and saving/clearing a private KBB reference. Test KBB values were cleared. Mobile styling is implemented with responsive breakpoints; a physical mobile-device test was not performed. Deployment and the final health job succeeded in [Actions run 46221228400](https://github.com/cristian1tamu/arteon-watch/actions/runs/46221228400).
