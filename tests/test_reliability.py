import unittest
from datetime import datetime, timedelta, timezone
from monitor.reliability import record_check
from monitor.engine import monitor, empty_db
from monitor.fetch import Response
from monitor.parse import recognized_inventory
from test_monitor import raw, html, SOURCE, URL


class ReliabilityTests(unittest.TestCase):
    def state(self, status="success"):
        return dict(status=status, unique_vins=1, new_vins=0, discovery_vins=1, errors=[])

    def history(self, count, interval, trigger="schedule", failure=False):
        previous = {}
        for i in range(count):
            timestamp = (datetime(2026, 11, 20, tzinfo=timezone.utc) + timedelta(hours=i * interval)).isoformat()
            current = self.state("failed" if failure and i % 3 == 0 else "success")
            record_check(current, previous, timestamp, trigger)
            previous = current
        return current["reliability"]

    def test_manual_reruns_cannot_qualify(self):
        self.assertEqual(self.history(25, 1, "workflow_dispatch")["assessment"], "insufficient_runs")
        self.assertEqual(self.history(25, .01)["assessment"], "collecting")

    def test_full_day_and_failures(self):
        self.assertEqual(self.history(25, 1)["assessment"], "reliable")
        self.assertEqual(self.history(25, 1, failure=True)["assessment"], "degraded")
        self.assertEqual(self.history(5, 6)["assessment"], "insufficient_runs")

    def test_generic_inventory_navigation_is_not_feed(self):
        self.assertFalse(recognized_inventory('<nav>Browse inventory</nav><h1>Welcome</h1>'))
        self.assertTrue(recognized_inventory(html(raw(name='2020 Volkswagen Golf'))))

    def test_unique_counts_and_discovery_without_prior_database(self):
        listing = 'https://dealer.example/2023-arteon'
        class Fake:
            def get(self, url):
                return Response(url, html(raw(url=listing)) + f'<a href="{listing}">Arteon</a>')
        db = empty_db()
        monitor(db, {'sources': [{**SOURCE, 'kind': 'inventory'}]}, Fake(), '2026-11-20T10:00:00Z')
        s = db['sources']['test']
        self.assertEqual(s['retrieved_listings'], 2)
        self.assertEqual(s['unique_vins'], 1)
        self.assertEqual(s['new_vins'], 1)
        self.assertEqual(s['discovery_vins'], 1)
        self.assertEqual(db['coverage']['proven_discovery_sources'], 1)

    def test_sitemap_without_vehicle_evidence_is_partial(self):
        class Fake:
            def get(self, url):
                return Response(url, '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://dealer.example/about</loc></url></urlset>')
        db = empty_db()
        monitor(db, {'sources': [{**SOURCE, 'kind': 'sitemap'}]}, Fake(), '2026-11-20T10:00:00Z')
        self.assertEqual(db['sources']['test']['status'], 'partial')
        self.assertEqual(db['coverage']['healthy_sources'], 0)


if __name__ == '__main__':
    unittest.main()
