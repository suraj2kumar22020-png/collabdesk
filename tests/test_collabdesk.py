import contextlib
import io
import json
import os
import tempfile
import unittest

from collabdesk.analytics import stats
from collabdesk.cli import main as cli_main
from collabdesk.db import DB
from collabdesk.documents import invoice_html, invoice_totals, mediakit_html, upi_link
from collabdesk.importer import import_stats_csv, parse_stats_csv
from collabdesk.rates import estimate_rate, rate_card


class TestRates(unittest.TestCase):
    def test_estimate(self):
        r = estimate_rate(100000, 50000, 4.0, "tech", "integration_60s")
        self.assertEqual(r["fair"], 37500)
        self.assertLess(r["low"], r["fair"])
        self.assertGreater(r["high"], r["fair"])

    def test_fallback_views_and_engagement(self):
        r = estimate_rate(100000, 0, 8.0, "finance", "dedicated_video")
        self.assertIn("est.", r["basis"])
        self.assertGreater(r["fair"], 0)

    def test_bad_deliverable(self):
        with self.assertRaises(ValueError):
            estimate_rate(1, 1, 1, "tech", "nope")

    def test_rate_card_all(self):
        self.assertEqual(len(rate_card({"followers": 1000})), 6)


class TestDocuments(unittest.TestCase):
    def test_gst_intra(self):
        t = invoice_totals(100000, 18, intra_state=True)
        self.assertEqual((t["cgst"], t["sgst"], t["total"]), (9000, 9000, 118000))

    def test_gst_inter(self):
        t = invoice_totals(100000, 18, intra_state=False)
        self.assertEqual((t["igst"], t["total"]), (18000, 118000))

    def test_upi(self):
        self.assertTrue(upi_link("a@upi", "A B", 100).startswith("upi://pay?pa=a%40upi"))


class TestFlow(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.db.set_profile(name="Creator", handle="@c", niche="tech",
                            followers=100000, avg_views=50000,
                            engagement_rate=4.0, upi_id="c@upi")

    def test_deal_to_paid(self):
        b = self.db.add_brand("Brand")
        d = self.db.add_deal(b, "Integration", 50000)
        dv = self.db.add_deliverable(d, "integration_60s", due="2020-01-01")
        self.assertEqual(len(stats(self.db)["overdue_deliverables"]), 1)
        self.db.complete_deliverable(dv, "https://example.com/v")
        inv = self.db.create_invoice(d)
        self.assertEqual(self.db.deal(d)["stage"], "invoiced")
        self.assertEqual(stats(self.db)["unpaid_total"], 50000)
        self.db.mark_paid(inv["id"])
        s = stats(self.db)
        self.assertEqual(s["paid_total"], 50000)
        self.assertEqual(s["win_rate_pct"], 100.0)

    def test_html_escapes(self):
        b = self.db.add_brand("<script>x</script>")
        d = self.db.add_deal(b, "Deal <b>", 1000)
        inv = self.db.create_invoice(d)
        html = invoice_html(self.db.profile(), self.db.deal(d), inv)
        self.assertNotIn("<script>x</script>", html)
        self.assertIn("INV-", html)
        self.assertIn("Rate card", mediakit_html(self.db.profile(),
                                                 rate_card(self.db.profile())))

    def test_bad_stage(self):
        b = self.db.add_brand("B")
        with self.assertRaises(ValueError):
            self.db.add_deal(b, "x", stage="nope")


YOUTUBE_CSV = (
    "Date,Views,Watch time (hours),Subscribers,Likes,Dislikes,Comments,Shares\n"
    "2026-01-01,1000,50,500,50,2,10,5\n"
    "2026-01-02,3000,150,600,150,3,30,15\n")
INSTAGRAM_CSV = (
    "Date,Followers,Reach,Impressions,Likes,Comments,Saves,Shares\n"
    "2026-01-01,10000,5000,8000,200,20,30,10\n"
    "2026-01-02,10500,6000,9000,300,30,40,20\n")


class TestCsvImport(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.db.set_profile(name="Creator", handle="@c", niche="tech")

    def test_youtube_export(self):
        p = import_stats_csv(self.db, io.StringIO(YOUTUBE_CSV))
        self.assertEqual(p["followers"], 600)          # latest Subscribers
        self.assertEqual(p["avg_views"], 2000)         # mean of Views
        self.assertEqual(p["engagement_rate"], 6.5)    # 260 / 4000 * 100
        self.assertEqual(p["platform"], "YouTube")
        self.assertEqual(self.db.profile()["followers"], 600)

    def test_instagram_export(self):
        p = import_stats_csv(self.db, INSTAGRAM_CSV)
        self.assertEqual(p["followers"], 10500)
        self.assertEqual(p["avg_views"], 5500)         # mean of Reach
        self.assertEqual(p["engagement_rate"], 5.91)   # 650 / 11000 * 100
        self.assertEqual(p["platform"], "Instagram")

    def test_generic_summary_csv(self):
        p = import_stats_csv(
            self.db, "followers,avg_views,engagement_rate\n250000,80000,4.5\n")
        self.assertEqual((p["followers"], p["avg_views"],
                          p["engagement_rate"]), (250000, 80000, 4.5))

    def test_preamble_quoted_numbers_and_out_of_order_dates(self):
        text = ("Channel analytics\nLast 28 days\n\n"
                "Date,Views,Watch time (hours),Subscribers,Likes,Comments,Shares\n"
                '2026-01-02,"3,000",150,600,150,30,15\n'
                '2026-01-01,"1,000",50,500,50,10,5\n')
        r = parse_stats_csv(text)
        self.assertEqual(r["followers"], 600)  # latest by date, not last row
        self.assertEqual(r["avg_views"], 2000)

    def test_gained_lost_applied_to_existing_count(self):
        self.db.set_profile(followers=1000)
        text = ("Date,Views,Subscribers gained,Subscribers lost,Likes\n"
                "2026-01-01,1000,40,5,50\n2026-01-02,2000,60,10,100\n")
        p = import_stats_csv(self.db, text)
        self.assertEqual(p["followers"], 1085)

    def test_explicit_platform_overrides_detection(self):
        r = parse_stats_csv("followers,views\n10,100\n", platform="instagram")
        self.assertEqual(r["platform"], "Instagram")

    def test_missing_stats_kept_when_not_in_export(self):
        self.db.set_profile(followers=777, avg_views=33)
        p = import_stats_csv(self.db, "Date,Views,Likes\n2026-01-01,1000,50\n")
        self.assertEqual(p["followers"], 777)  # no followers column: untouched
        self.assertEqual(p["avg_views"], 1000)

    def test_bad_csv_raises(self):
        with self.assertRaises(ValueError):
            parse_stats_csv("foo,bar\n1,2\n")
        with self.assertRaises(ValueError):
            parse_stats_csv("Date,Views\n")  # header only, no rows
        with self.assertRaises(ValueError):
            parse_stats_csv("Date,Views\n2026-01-01,-\n")  # no values

    def test_missing_file_raises_oserror(self):
        with self.assertRaises(OSError):
            import_stats_csv(self.db, "/nonexistent/stats.csv")

    def test_cli_import_and_profile_import(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "yt.csv")
            with open(path, "w") as f:
                f.write(YOUTUBE_CSV)
            dbpath = os.path.join(d, "t.db")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli_main(["--db", dbpath, "import", path])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out.getvalue())["followers"], 600)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli_main(["--db", dbpath, "profile", "import", path])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out.getvalue())["avg_views"], 2000)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cli_main(["--db", dbpath, "import",
                               os.path.join(d, "nope.csv")])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
