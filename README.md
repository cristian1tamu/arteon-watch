# Arteon Watch

A free, independently operated Volkswagen Arteon dashboard with a real hourly Python monitor, permanent observed price history in Git, and static GitHub Pages hosting. No API key, paid data subscription, backend server, or browser scraping service is required.

**Coverage is partial.** The search has no geographic radius restriction, but checks only the public dealer sources in [`config/sources.json`](config/sources.json). It does **not** search every US dealer, scrape prohibited aggregators, provide a licensed nationwide feed, or retrieve complete maintenance histories. These limits are also visible in the dashboard. See [source coverage and live validation](docs/SOURCES.md).

## Open the dashboard

**Live dashboard: [cristian1tamu.github.io/arteon-watch](https://cristian1tamu.github.io/arteon-watch/).** GitHub Pages is enabled with GitHub Actions, and the deployment and monitoring health jobs have succeeded. The owner completed the one-time Pages setting; the steps below document setup for a fork or future repair.

## One-time GitHub settings

1. Keep this repository **public** to use free GitHub-hosted Actions and GitHub Pages without a paid plan. Do not put private documents or credentials in it.
2. Open [Settings → Pages](https://github.com/cristian1tamu/arteon-watch/settings/pages). Under **Build and deployment → Source**, select **GitHub Actions**. No custom domain is needed.
3. Under **Settings → Actions → General**, allow GitHub Actions and the official `actions/*` actions. The monitoring job explicitly requests `contents: write`; repository/organization policies must permit that request. If the repository denies the bot's data commits, enable **Read and write permissions** under **Workflow permissions**, or have an administrator allow this workflow's requested write permission. No “create and approve pull requests” permission is needed.
4. If branch protection or a ruleset prevents `github-actions[bot]` from updating `data/vehicles.json` on `main`, configure a narrowly scoped allowed writer or use a dedicated data branch and adapt the workflow. Do not disable unrelated protection just to force a deployment. This fresh repository uses `main` for both code and data.
5. Open [Actions](https://github.com/cristian1tamu/arteon-watch/actions), select **Monitor and deploy**, and choose **Run workflow**. If prompted, enable workflows in the repository. Ensure the `github-pages` environment permits deployments from `main`; required reviewers will pause deployment.
6. Verify **monitor**, **deploy**, and **health** jobs succeed, then open the URL reported by the deployment job. The dashboard's timestamp must match a real retrieval, not merely the deployment time.

The connector used during implementation could push repository content but received **HTTP 403: Resource not accessible by integration** when enabling Pages. The owner may need to perform step 2 directly. No personal access token is required or stored.

## Automatic operation

`.github/workflows/monitor.yml` runs at minute **17 of every hour (UTC)**, on code pushes to `main`, and manually. GitHub schedules are best-effort, can be delayed, and run only from the default branch. GitHub may disable schedules in public repositories after 60 days without activity; inspect Actions and re-enable if necessary. Normal data commits create activity, but do not rely on a strict scheduling SLA.

Each run:

1. Runs the parser, retention, selection, and calculator tests.
2. Checks robots rules and retrieves allowlisted public HTTPS sources with timeouts, response-size limits, and a minimum one-second per-host interval (honoring larger advertised crawl delays).
3. Parses JSON-LD or published inventory microdata; discovers new Arteon detail links through configured inventory pages and bounded sitemap traversal.
4. Rechecks previously discovered detail URLs even when they disappear from search results.
5. Deduplicates by VIN, appends price changes per source, and writes the database atomically.
6. Commits the database before uploading the static Pages artifact and deploying it. Concurrency is serialized; no force-push is used.
7. Publishes failures and stale data too. If **all** listing retrievals fail, the final health job fails visibly **after** publishing the warning state.

Only `web/` and `data/vehicles.json` enter the Pages artifact. `GITHUB_TOKEN` stays in Actions; no credentials reach the dashboard. There are no analytics, third-party scripts, remotely loaded images, or server-side visitor records. The calculator and optional manually entered KBB reference use local browser storage only.

## Search rules

| Trim | Years | Maximum advertised price | Maximum miles | Drivetrain |
|---|---|---:|---:|---|
| SEL Premium R-Line | 2022–2023 | $38,000 | 50,000 | 4Motion / AWD |
| SEL R-Line | 2022–2023 | $25,000 | 40,000 | 4Motion / AWD |

VW CPO claims and light interiors rank higher. CPO is labeled **VW CPO advertised**, not independently certified. Generic “certified” labels do not establish Volkswagen program enrollment. Unknown price, mileage, trim, year, or drivetrain cannot qualify a normal listing as a match. Known candidates outside budget stay in the database so later reductions can qualify them.

**Always monitor:** `WVWTR7AN5PE016424` at Tom Wood Volkswagen and `WVWTR7AN7PE011533` at Chapman Volkswagen Scottsdale, regardless of price/mileage. Priority vehicles bypass price/mileage filters, but other explicit filters still apply.

**Exclude:** `WVWTR7AN3PE009326` for user-reported modified/lowered suspension. `WVWTR7AN0PE012460` remains excluded above $27,000 or when price is unknown, because of user-reported significant HVAC repairs. At $27,000 or less it must still satisfy the normal model/mileage/drivetrain rules. These are user-supplied cautions, not fabricated retrieved service events. Both appear in the Excluded view even before any price has been verified.

## Data semantics

| State | Meaning |
|---|---|
| Freshly retrieved | Explicit advertised availability, last successful snapshot within 3 hours, and no later failed check for that source |
| Historical / stale | A failed retrieval or snapshot older than 3 hours; last price retained with its original timestamp |
| Unverified | No successful listing snapshot, unknown availability, or missing required facts |
| Listing removed | Direct known listing returns 404/410 or explicitly advertises unavailable; **not proof of sale** |

Source errors never erase records. Missing inventory results never confirm removals. Different source prices are retained separately; changes between different dealers/URLs are never shown as price reductions. The displayed snapshot comes from one source, with its date, so old fields are not silently labeled fresh. Conflicting same-run prices are flagged.

`price_history` is never pruned. The first price is the first **observed** price, not an original selling price; charts do not invent earlier history or interpolate across sources. Unchanged-price checks update snapshot freshness without duplicating a price event. Run summaries retain seven days; Git commits retain older database states. Back up the Git repository if permanent retention is critical; deleting the repository destroys its retained history.

Days on market remain unknown unless a source establishes them. **Days tracked** measures time since this monitor first saw the VIN, a lower bound rather than a listing age. Maintenance history remains unknown without a verified report. VIN-scoped dealer descriptions can raise review flags; general owner reviews and equipment lists do not become service records. VIN-specific warranty eligibility, original in-service dates, and warranty expiration are not guessed.

## Texas calculator and KBB

The calculator models 6.25% Texas motor vehicle tax on purchase price plus taxable add-ons, less an eligible same-transaction trade allowance, with a floor of zero. Additional doc fees are modeled as non-taxable and title/registration/transport are adjustable estimates. Move taxable fees into the taxable-add-ons field. OTD is the purchase total **before** trade payment credit; the separate balance subtracts the trade allowance. Financing, trade payoff, other-state tax credits, and private-party presumptive-value rules are not modeled. Don't double-count dealer fees already included in an advertised price. [Texas Comptroller guidance](https://comptroller.texas.gov/taxes/motor-vehicle/faq.php).

KBB is provided as a manual valuation reference, with an optional local-only amount and date saved per VIN. It never enters dealer price history or implies an independently verified appraisal. [KBB's terms](https://www.kbb.com/company/terms-of-service/) prohibit systematic automated extraction; a free authorized KBB feed was not available. No KBB logo or endorsement is implied.

## Run locally

Python 3.12+ for monitoring/building; Node 22+ for JavaScript tests. The monitor has **no third-party Python dependencies**.

```sh
python -m unittest discover -s tests -v
node --test tests/model.test.mjs
python -m monitor.engine
python -m monitor.build
python -m http.server 3000 --bind 127.0.0.1 --directory dist
```

Open `http://localhost:3000`. Use an HTTP server rather than `file://`, which blocks module/data fetches in many browsers. A focused live check can write to a disposable database without modifying production history:

```sh
python -m monitor.engine --only tom-wood-priority,chapman-priority --database /tmp/arteon-live-check.json
```

## Add or repair a source

Edit `config/sources.json`. Set a stable `id`, human-readable `name`, public HTTPS `url`, `kind` (`listing`, `inventory`, or `sitemap`), and optional `state`, `location`, `vin`, and `adapter` (`dealer_com`, `chapman`, or `generic`). Review the site's access terms first. Do not add sources requiring scraping against their terms, login, CAPTCHA bypass, paid access, private endpoints, or proxy/fingerprint evasion. Robots restrictions are rechecked every run; robots permission alone is not a license.

Prefer the actual selling dealer's VIN detail page. Inventory/sitemap discovery is bounded by `max_pages`; a page-cap warning means incomplete discovery. Add regional or national dealer-network sources to broaden coverage, and report actual coverage rather than claiming exhaustive nationwide results. A renamed URL should be added as a new source observation; never rewrite old price evidence. Add a reduced real-data regression fixture before changing parser logic.

If a listing starts returning a challenge, 403/429, or unrecognized markup, fix the source configuration or disable it with a reason. The monitor does not attempt to bypass restrictions. Inspect the source-health table and Actions summary to distinguish these errors from confirmed URL removals.
