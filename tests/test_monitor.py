"""Synthetic fixtures test policy edges; live extracted fixtures test real adapters."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from monitor.engine import (empty_db, seed, apply_observation, fail_url, summarize,
                            eligibility, monitor, atomic_json, EXCLUDED, CONDITIONAL)
from monitor.fetch import Client, FetchError, Response, public_url, robots_policy
from monitor.parse import normalize, parse_listings

VIN = "WVWTR7AN8PE011623"
T1 = "2026-11-20T10:00:00Z"
T2 = "2026-11-21T10:00:00Z"
URL = "https://dealer.example/listing"
SOURCE = {"id": "test", "name": "Synthetic test dealer", "url": URL}


def raw(**kwargs):
    return {"@type": "Car", "name": "2023 Volkswagen Arteon SEL Premium R-Line", "model": "Arteon", "vehicleIdentificationNumber": VIN, "vehicleModelDate": 2023, "driveWheelConfiguration": "AllWheelDriveConfiguration", "offers": {"price": 35000, "priceCurrency": "USD", "availability": "InStock"}, "mileageFromOdometer": {"value": 42000, "unitCode": "SMI"}, **kwargs}


def record(price=35000):
    r = normalize(raw(), URL, SOURCE)
    r["price"] = price
    return r


def html(data):
    return '<html><script type="application/ld+json">' + json.dumps(data) + '</script></html>'


class ParsingTests(unittest.TestCase):
    def test_extracts_nested_graph_and_valid_vin(self):
        records, _ = parse_listings(html({"@graph": [raw()]}), URL, SOURCE)
        self.assertEqual(records[0]["price"], 35000)
        self.assertEqual(records[0]["drivetrain"], "4Motion / AWD")

    def test_invalid_vin_rejected(self):
        self.assertIsNone(normalize(raw(vehicleIdentificationNumber="NOT-A-VIN"), URL, SOURCE))

    def test_non_usd_or_missing_price_is_unknown(self):
        self.assertIsNone(normalize(raw(offers={"price": 35000, "priceCurrency": "CAD"}), URL, SOURCE)["price"])
        self.assertIsNone(normalize(raw(offers={"price": "Call for price", "priceCurrency": "USD"}), URL, SOURCE)["price"])

    def test_kilometers_never_misreported_as_miles(self):
        self.assertIsNone(normalize(raw(mileageFromOdometer={"value": 42000, "unitCode": "KMT"}), URL, SOURCE)["mileage"])

    def test_unknown_drivetrain_not_inferred_from_model(self):
        self.assertIsNone(normalize(raw(driveWheelConfiguration=""), URL, SOURCE)["drivetrain"])

    def test_premium_not_misclassified_as_regular_sel(self):
        self.assertEqual(normalize(raw(), URL, SOURCE)["trim"], "SEL Premium R-Line")
        self.assertEqual(normalize(raw(name="2023 Volkswagen Arteon SEL R-Line 4Motion"), URL, SOURCE)["trim"], "SEL R-Line")

    def test_nav_cpo_and_generic_reviews_not_vehicle_evidence(self):
        page = html(raw()) + '<nav>Volkswagen Certified Pre-Owned Details</nav><p>Owner review: HVAC compressor replaced</p>'
        r = parse_listings(page, URL, SOURCE)[0][0]
        self.assertEqual(r["cpo"], "unknown")
        self.assertEqual(r["service_flags"], [])

    def test_vin_scoped_description_flags_service(self):
        r = normalize(raw(description="HVAC compressor replaced. Volkswagen Certified Pre-Owned Details"), URL, SOURCE)
        self.assertEqual(len(r["service_flags"]), 1)
        self.assertEqual(r["cpo"], "vw_advertised")

    def test_dealer_com_notes_are_scoped(self):
        page = html(raw()) + '<div id="dealernotes1-collapse">Certified. Volkswagen Certified Pre-Owned Details</div><article>Owner review: HVAC compressor replaced</article>'
        r = parse_listings(page, URL, {**SOURCE, "adapter": "dealer_com"})[0][0]
        self.assertEqual(r["cpo"], "vw_advertised")
        self.assertFalse(r["service_flags"])

    def test_microdata_inventory(self):
        page = f'''<li itemscope itemtype="https://schema.org/Car"><meta itemprop="vehicleIdentificationNumber" content="{VIN}"><a itemprop="url" href="/2023-arteon"><span itemprop="name">2023 Volkswagen Arteon SEL Premium R-Line</span></a><span itemprop="price" content="32000"></span><meta itemprop="priceCurrency" content="USD"><meta itemprop="availability" content="InStock"><span itemprop="value">39,000</span><meta itemprop="unitCode" content="SMI"></li>'''
        r = parse_listings(page, URL, SOURCE)[0][0]
        self.assertEqual(r["price"], 32000)
        self.assertEqual(r["mileage"], 39000)
        self.assertEqual(r["listing_url"], "https://dealer.example/2023-arteon")

    def test_live_extracted_fixtures(self):
        paths = list((Path(__file__).parent / "fixtures").glob("*.json"))
        self.assertGreaterEqual(len(paths), 2, "Real-listing regression fixtures must be present")
        for path in paths:
            f = json.loads(path.read_text())
            if "inventory_fixtures" in f:
                for case in f["inventory_fixtures"]:
                    page = '<script id="__NUXT_DATA__" type="application/json">' + json.dumps(case["nuxt_data"]) + '</script>'
                    rows, links = parse_listings(page, case["url"], {"adapter": "chapman"})
                    self.assertEqual(rows, [], "Inventory pricing must not be inferred from MSRP")
                    self.assertEqual(links, [case["expected_url"]])
                continue
            r = parse_listings(html(f["json_ld"]) + f.get("scoped_html", ""), f["url"], f["source"])[0][0]
            for key, value in f["expected"].items():
                self.assertEqual(r[key], value, f"{path.name}: {key}")


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.db = empty_db()
        apply_observation(self.db, record(), "test", T1, "digest1")

    def test_dedup_vin_and_permanent_history(self):
        apply_observation(self.db, record(34000), "test", T2, "digest2")
        self.assertEqual(len(self.db["vehicles"]), 1)
        self.assertEqual([p["price"] for p in self.db["vehicles"][VIN]["price_history"]], [35000, 34000])
        self.assertEqual(self.db["vehicles"][VIN]["price_history"][-1]["change"], -1000)

    def test_no_fake_reduction_between_sources(self):
        r = record(31000)
        r["listing_url"] = "https://second.example/listing"
        apply_observation(self.db, r, "second", T2, "digest2")
        self.assertIsNone(self.db["vehicles"][VIN]["price_history"][-1]["change"])

    def test_unchanged_and_missing_prices_do_not_destroy_history(self):
        apply_observation(self.db, record(), "test", T2, "digest2")
        apply_observation(self.db, record(None), "test", T2, "digest3")
        summarize(self.db, T2)
        self.assertEqual(len(self.db["vehicles"][VIN]["price_history"]), 1)
        self.assertIsNone(self.db["vehicles"][VIN]["price"])

    def test_failure_is_stale_not_removed(self):
        fail_url(self.db, URL, T2, "HTTP 403", 403)
        summarize(self.db, T2)
        v = self.db["vehicles"][VIN]
        self.assertEqual(v["status"], "stale")
        self.assertEqual(v["snapshot_at"], T1)
        self.assertEqual(v["price"], 35000)

    def test_direct_404_marks_listing_removed_keeps_history(self):
        fail_url(self.db, URL, T2, "HTTP 404", 404)
        summarize(self.db, T2)
        self.assertEqual(self.db["vehicles"][VIN]["status"], "removed")
        self.assertEqual(len(self.db["vehicles"][VIN]["price_history"]), 1)

    def test_one_removed_source_does_not_remove_available_vehicle(self):
        r = record(34000); r["listing_url"] = "https://second.example/listing"
        apply_observation(self.db, r, "second", T2, "digest2")
        fail_url(self.db, URL, T2, "HTTP 404", 404)
        summarize(self.db, T2)
        self.assertEqual(self.db["vehicles"][VIN]["status"], "available")

    def test_explicit_sold_out_and_reappearance(self):
        r = record(); r["availability"] = "removed"
        apply_observation(self.db, r, "test", T2, "digest2"); summarize(self.db,T2)
        self.assertEqual(self.db["vehicles"][VIN]["status"], "removed")
        apply_observation(self.db, record(), "test", T2, "digest3"); summarize(self.db,T2)
        self.assertEqual(self.db["vehicles"][VIN]["status"], "available")

    def test_no_synthetic_seed_prices(self):
        seed(self.db)
        self.assertNotIn("price", self.db["vehicles"]["WVWTR7AN5PE016424"])

    def test_atomic_save_and_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "records.json"
            atomic_json(p,self.db)
            self.assertEqual(json.loads(p.read_text()),self.db)


class CriteriaTests(unittest.TestCase):
    def test_limits_inclusive(self):
        v = record(38000); v["mileage"] = 50000
        self.assertEqual(eligibility(v)[0],"match")
        v["price"] = 38001
        self.assertEqual(eligibility(v)[0],"outside_criteria")
        v.update(trim="SEL R-Line",price=25000,mileage=40000)
        self.assertEqual(eligibility(v)[0],"match")
        v["mileage"] = 40001
        self.assertEqual(eligibility(v)[0],"outside_criteria")

    def test_priority_bypasses_limits(self):
        v = record(90000); v.update(vin="WVWTR7AN5PE016424",mileage=100000)
        self.assertEqual(eligibility(v)[0],"priority")

    def test_both_exclusions_and_conditional_threshold(self):
        v = record(10000); v["vin"] = EXCLUDED
        self.assertEqual(eligibility(v)[0],"excluded")
        v.update(vin=CONDITIONAL,price=27001)
        self.assertEqual(eligibility(v)[0],"excluded")
        v["price"] = 27000
        self.assertEqual(eligibility(v)[0],"match")
        v["price"] = None
        self.assertEqual(eligibility(v)[0],"excluded")


class RetrievalTests(unittest.TestCase):
    def test_robots_wildcards_specificity_and_delay(self):
        robots = 'User-agent: *\nDisallow: /api/\nDisallow: /*.json$\nAllow: /api/public\nCrawl-delay: 2\n'
        self.assertEqual(robots_policy(robots,"https://test.example/api/private"),(False,2.0))
        self.assertTrue(robots_policy(robots,"https://test.example/api/public")[0])
        self.assertFalse(robots_policy(robots,"https://test.example/price.json")[0])
        self.assertTrue(robots_policy(robots,"https://test.example/price.json/other")[0])

    def test_specific_agent_rules_override_wildcard(self):
        self.assertTrue(robots_policy('User-agent: *\nDisallow: /\nUser-agent: ArteonWatch\nAllow: /',URL)[0])

    def test_private_addresses_rejected(self):
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]):
            with self.assertRaises(FetchError):public_url('https://localhost/')

    def test_robots_error_is_not_permission(self):
        client=Client()
        with patch('monitor.fetch.public_url',return_value=__import__('urllib.parse',fromlist=['urlsplit']).urlsplit(URL)), patch.object(client,'_raw',side_effect=FetchError('HTTP 403',403)):
            with self.assertRaisesRegex(FetchError,'robots.txt could not be verified'):client.get(URL)

    def test_missing_inventory_does_not_prove_removal(self):
        db=empty_db();apply_observation(db,record(),'test',T1,'d')
        class Fake:
            def get(self,url):
                if url==URL:raise FetchError('HTTP 503',503)
                return Response(url,'<html>Inventory: no vehicles</html>')
        monitor(db,{'sources':[{**SOURCE,'url':'https://dealer.example/inventory','kind':'inventory'}]},Fake(),T2)
        self.assertEqual(db['vehicles'][VIN]['status'],'stale')
        self.assertEqual(db['vehicles'][VIN]['price_history'][0]['price'],35000)
        self.assertIsNone(db['last_success_at'])

    def test_redirect_to_unrelated_vin_is_failure(self):
        db=empty_db();apply_observation(db,record(),'test',T1,'d')
        class Fake:
            def get(self,url):return Response('https://dealer.example/inventory',html(raw(vehicleIdentificationNumber='WVWTR7AN7PE011533')))
        monitor(db,{'sources':[{**SOURCE,'vin':VIN}]},Fake(),T2)
        self.assertEqual(db['vehicles'][VIN]['status'],'stale')


if __name__ == '__main__':
    unittest.main()
