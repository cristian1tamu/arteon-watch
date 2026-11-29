"""Append-only price evidence, VIN deduplication, and conservative availability."""
import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from .fetch import Client, FetchError
from .parse import parse_listings, listing_links, recognized_inventory
from .reliability import record_check

ROOT = Path(__file__).resolve().parents[1]
PRIORITY = {"WVWTR7AN5PE016424": "Tom Wood Volkswagen", "WVWTR7AN7PE011533": "Chapman Volkswagen Scottsdale"}
EXCLUDED = "WVWTR7AN3PE009326"
CONDITIONAL = "WVWTR7AN0PE012460"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def empty_db():
    return {"schema_version": 1, "last_attempt_at": None, "last_success_at": None, "vehicles": {}, "sources": {}, "runs": []}


def seed(db):
    for vin, dealer in PRIORITY.items():
        db["vehicles"].setdefault(vin, {"vin": vin, "dealer": dealer, "priority": True, "first_seen_at": None, "observations": {}, "price_history": [], "status": "unverified"})
    for vin in (EXCLUDED, CONDITIONAL):
        db["vehicles"].setdefault(vin, {"vin": vin, "priority": False, "first_seen_at": None, "observations": {}, "price_history": [], "status": "unverified"})


def eligibility(v):
    if v["vin"] == EXCLUDED:
        return "excluded", "User exclusion: modified/lowered suspension (user-reported)"
    if v["vin"] == CONDITIONAL and (v.get("price") is None or v["price"] > 27000):
        return "excluded", "User exclusion: significant HVAC repairs; reconsider only at $27,000 or less (user-reported)"
    if v["vin"] in PRIORITY:
        return "priority", "Always monitored regardless of price or mileage"
    if any(v.get(k) is None for k in ("year", "price", "mileage", "drivetrain")) or v.get("trim") == "Unknown":
        return "unverified", "Required year, trim, price, mileage or AWD evidence missing"
    if v["year"] not in (2022, 2023) or v["drivetrain"] != "4Motion / AWD":
        return "outside_criteria", "Requires model year 2022–2023 and 4Motion / AWD"
    price_limit, miles_limit = (38000, 50000) if v["trim"] == "SEL Premium R-Line" else (25000, 40000) if v["trim"] == "SEL R-Line" else (0, 0)
    if v["price"] <= price_limit and v["mileage"] <= miles_limit:
        return "match", "Meets configured trim, price and mileage limits"
    return "outside_criteria", f"Trim limit: ${price_limit:,} / {miles_limit:,} miles"


def apply_observation(db, record, source_id, timestamp, digest):
    vin, url = record["vin"], record["listing_url"]
    vehicle = db["vehicles"].setdefault(vin, {"vin": vin, "priority": vin in PRIORITY, "first_seen_at": timestamp, "observations": {}, "price_history": []})
    vehicle["first_seen_at"] = vehicle.get("first_seen_at") or timestamp
    old = vehicle["observations"].get(url, {})
    observation = {**record, "source_id": source_id, "observed_at": timestamp, "last_attempt_at": timestamp, "fetch_status": "success", "evidence_sha256": digest}
    vehicle["observations"][url] = observation
    price = record.get("price")
    # A missing price never turns into a price reduction or erases old evidence.
    prior_prices = [x for x in vehicle["price_history"] if x["source_url"] == url]
    previous = prior_prices[-1]["price"] if prior_prices else None
    if price is not None and price != previous:
        vehicle["price_history"].append({"at": timestamp, "price": price, "source_url": url, "source_id": source_id, "evidence_sha256": digest, "change": price - previous if previous is not None else None})
    return old


def fail_url(db, url, timestamp, reason, status=None):
    for vehicle in db["vehicles"].values():
        if url not in vehicle["observations"]:
            continue
        obs = vehicle["observations"][url]
        obs.update(last_attempt_at=timestamp, fetch_status="failed", error=reason)
        # Only a direct listing 404/410 proves that URL was removed. Not that the car sold.
        if status in (404, 410):
            obs.update(fetch_status="removed", availability="removed", removed_at=timestamp)


def summarize(db, timestamp):
    for v in db["vehicles"].values():
        observations = list(v["observations"].values())
        if observations:
            candidates = sorted(observations, key=lambda o: (o.get("fetch_status") == "success" and o.get("availability") != "removed", o.get("observed_at", ""), o.get("price") is not None, o.get("cpo") == "vw_advertised"), reverse=True)
            best = candidates[0]
            # Keep each display snapshot internally consistent; never attach fresh timestamps to old fields.
            for key, value in best.items():
                if key not in ("source_id", "observed_at", "last_attempt_at", "fetch_status", "evidence_sha256", "error"):
                    v[key] = value
            v["selected_source_id"] = best["source_id"]
            v["last_seen_at"] = max(o["observed_at"] for o in observations)
            v["snapshot_at"] = best["observed_at"]
            v["last_attempt_at"] = max(o["last_attempt_at"] for o in observations)
            if all(o.get("availability") == "removed" for o in observations):
                v["status"] = "removed"
            elif best["fetch_status"] != "success":
                v["status"] = "stale"
            else:
                v["status"] = "available" if best["availability"] == "available" else "unverified"
            current_prices = {o["price"] for o in observations if o.get("fetch_status") == "success" and o.get("availability") != "removed" and o.get("price") is not None and o["observed_at"] == timestamp}
            v["price_conflict"] = len(current_prices) > 1
        v["eligibility"], v["eligibility_reason"] = eligibility(v)
        v["user_notes"] = []
        if v["vin"] == CONDITIONAL:
            v["user_notes"].append("User-reported significant HVAC repairs; only reconsider at $27,000 or less. Obtain repair documentation.")
        if v["vin"] == EXCLUDED:
            v["user_notes"].append("User-reported modified/lowered suspension; excluded.")


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
        temp = f.name
    os.replace(temp, path)


def sitemap_urls(body):
    root = ET.fromstring(body)
    return root.tag.endswith("sitemapindex"), [n.text for n in root.iter() if n.tag.endswith("}loc") and n.text]


def monitor(db, config, client=None, timestamp=None):
    client, timestamp = client or Client(), timestamp or now()
    seed(db)
    db["last_attempt_at"] = timestamp
    successes, attempted, discovered = 0, 0, 0
    for source in config["sources"]:
        sid = source["id"]
        previous_state = db["sources"].get(sid, {})
        if previous_state.get("url") != source["url"] or previous_state.get("kind") != source.get("kind", "listing"):
            previous_state = {}  # A changed feed needs a new reliability window.
        state = {"name": source["name"], "url": source["url"], "scope": source.get("scope", "Dealer inventory"), "state": source.get("state"), "last_attempt_at": timestamp, "last_success_at": db["sources"].get(sid, {}).get("last_success_at"), "errors": [], "retrieved_listings": 0, "pages_checked": 0}
        state.update(kind=source.get("kind", "listing"), unique_vins=0, new_vins=0, discovery_vins=0)
        db["sources"][sid] = state
        if not source.get("enabled", True):
            state.update(status="disabled", errors=[source.get("reason", "Not approved for monitoring")])
            continue
        pending = [(source["url"], source.get("kind", "listing"))]
        # Recheck known direct URLs even if they vanish from an inventory page.
        known = {o["listing_url"] for v in db["vehicles"].values() for o in v["observations"].values() if o["source_id"] == sid}
        pending += [(url, "listing") for url in sorted(known) if url != source["url"]]
        seen, checked_sitemaps, source_success = set(), 0, False
        retrieved_vins, discovered_vins, discovery_urls = set(), set(), set()
        while pending and len(seen) < source.get("max_pages", 20):
            url, kind = pending.pop(0)
            if url in seen:
                continue
            seen.add(url)
            attempted += 1
            state["pages_checked"] += 1
            try:
                response = client.get(url)
                digest = hashlib.sha256(response.body.encode()).hexdigest()
                if kind == "inventory_api":
                    # Dealer-published API supplies detail URLs. Facts and prices
                    # still require a successful VIN-scoped detail retrieval.
                    payload = json.loads(response.body)
                    if not isinstance(payload, dict) or payload.get("success") is not True or not isinstance(payload.get("vehicles"), list):
                        raise FetchError("Inventory API structure unrecognized")
                    found = listing_links([v["url"] for v in payload["vehicles"] if isinstance(v, dict) and isinstance(v.get("url"), str)], url)
                    discovery_urls.update(found)
                    pending += [(u, "listing") for u in found]
                    if not isinstance(payload.get("total"), int) or payload["total"] > len(payload["vehicles"]):
                        state["errors"].append({"url": url, "reason": "API result pagination incomplete; discovery limited"})
                    source_success = True
                    continue
                if kind == "sitemap":
                    index, urls = sitemap_urls(response.body)
                    if index:
                        # Bounded inventory sitemap traversal, no general site crawl.
                        children = [u for u in urls if urlsplit(u).netloc == urlsplit(url).netloc and any(k in u.lower() for k in ("inventory", "vehicle", "used", "certified"))]
                        for child in children[:5]:
                            pending.append((child, "sitemap"))
                    else:
                        found = listing_links(urls, url)
                        discovery_urls.update(found)
                        pending += [(u, "listing") for u in found]
                    checked_sitemaps += 1
                    source_success = True
                    continue
                records, links = parse_listings(response.body, response.url, source)
                if kind == "listing":
                    expected = source.get("vin") if url == source["url"] else next((v["vin"] for v in db["vehicles"].values() if url in v["observations"]), None)
                    if expected:
                        records = [r for r in records if r["vin"] == expected]
                    # Generic redirected inventory is not evidence that a listing sold.
                    if not records:
                        raise FetchError("No matching VIN-scoped listing data; availability unknown")
                elif not records and not listing_links(links, response.url) and not recognized_inventory(response.body):
                    raise FetchError("Inventory structure unrecognized; discovery incomplete")
                source_success = True
                if kind != "listing":
                    found = listing_links(links, response.url)
                    discovery_urls.update(found)
                    pending += [(u, "listing") for u in found]
                for record in records:
                    if record["year"] not in (2022, 2023) and record["vin"] not in PRIORITY:
                        continue
                    # Record all candidate prices, even outside budget, to detect later drops.
                    if record["vin"] not in db["vehicles"]:
                        discovered += 1
                        state["new_vins"] += 1
                    retrieved_vins.add(record["vin"])
                    if kind != "listing" or url in discovery_urls:
                        discovered_vins.add(record["vin"])
                    apply_observation(db, record, sid, timestamp, digest)
                    successes += 1
                    state["retrieved_listings"] += 1
                # A successful inventory response missing a VIN never marks it removed.
            except (FetchError, ET.ParseError, ValueError, RecursionError) as exc:
                reason = str(exc)[:180]
                state["errors"].append({"url": url, "reason": reason})
                if kind == "listing":
                    fail_url(db, url, timestamp, reason, getattr(exc, "status", None))
        if pending:
            state["errors"].append({"url": source["url"], "reason": "Page cap reached; discovery incomplete"})
        if checked_sitemaps and not discovered_vins:
            state["errors"].append({"url": source["url"], "reason": "Sitemap fetched but target vehicle discovery unverified"})
        state.update(unique_vins=len(retrieved_vins), discovery_vins=len(discovered_vins))
        if source_success:
            state["last_success_at"] = timestamp
        state["status"] = "partial" if source_success and state["errors"] else "success" if source_success else "failed"
        record_check(state, previous_state, timestamp, os.environ.get("GITHUB_EVENT_NAME", "local"))
        print(f"{sid}: {state['status']}; {state['retrieved_listings']} listings; {len(state['errors'])} errors", flush=True)
    if successes:
        db["last_success_at"] = timestamp
    summarize(db, timestamp)
    run = {"at": timestamp, "successful_observations": successes, "pages_attempted": attempted, "new_vins": discovered, "status": "success" if successes else "failed"}
    db["runs"] = (db["runs"] + [run])[-168:]
    current = [db["sources"][s["id"]] for s in config["sources"]]
    db["coverage"] = {"scope": "Nationwide US search intent; participating public dealer sources only", "complete": False, "limitation": "This is a partial dealer-source watchlist, not an exhaustive US inventory feed. Blocked and unconfigured dealerships are not searched.", "configured_sources": len(config["sources"]), "healthy_sources": sum(s["status"] == "success" and s["unique_vins"] > 0 for s in current), "proven_discovery_sources": sum(s["discovery_vins"] > 0 for s in current), "states": sorted({s["state"] for s in current if s.get("state") and s["unique_vins"] > 0})}
    return run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=ROOT / "data/vehicles.json")
    parser.add_argument("--config", type=Path, default=ROOT / "config/sources.json")
    parser.add_argument("--only", help="Comma-separated source IDs for a focused live check")
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    if args.only:
        config["sources"] = [s for s in config["sources"] if s["id"] in args.only.split(",")]
    db = json.loads(args.database.read_text()) if args.database.exists() else empty_db()
    if db.get("schema_version") != 1:
        raise SystemExit("Unsupported database schema; refusing to overwrite history")
    run = monitor(db, config)
    atomic_json(args.database, db)
    # Health JSON is saved even on total failure; Actions can still publish stale warnings.
    print(json.dumps(run))


if __name__ == "__main__":
    main()
