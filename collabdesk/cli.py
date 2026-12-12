"""Command-line interface: python -m collabdesk <command>."""
import argparse
import csv
import io
import json
import sys

from . import __version__
from .analytics import stats
from .db import DB, STAGES
from .documents import invoice_html, mediakit_html
from .importer import import_stats_csv
from .rates import DELIVERABLES, NICHES, estimate_rate, rate_card


def _print_rows(rows, cols):
    if not rows:
        print("(none)")
        return
    for r in rows:
        print("  ".join(f"{c}={r.get(c)}" for c in cols))


def seed_demo(db):
    db.set_profile(name="Demo Creator", handle="@democreator", platform="YouTube",
                   niche="tech", followers=250000, avg_views=80000,
                   engagement_rate=4.5, email="hello@example.com",
                   upi_id="demo@upi", city="Mumbai",
                   bio="Tech explainers in Hinglish.")
    b1 = db.add_brand("Acme Gadgets", "Priya", "priya@acme.example")
    b2 = db.add_brand("FitFuel", "Rohan", "rohan@fitfuel.example")
    d1 = db.add_deal(b1, "60s integration — new earbuds", 60000,
                     stage="negotiating", deadline="2026-12-20")
    d2 = db.add_deal(b2, "Dedicated video — protein launch", 150000,
                     stage="in_production", deadline="2026-12-28")
    db.add_deliverable(d2, "dedicated_video", "Main video", "2026-12-28")
    db.add_deliverable(d2, "short_reel", "Teaser short", "2026-12-26")
    print(f"Demo data seeded (brands {b1},{b2}; deals {d1},{d2}).")


def _do_import(db, src, platform=None):
    """Import stats from a CSV path ('-' reads stdin). Prints profile JSON."""
    source = sys.stdin if src == "-" else src
    try:
        profile = import_stats_csv(db, source, platform=platform)
    except (OSError, ValueError) as e:
        print(f"import failed: {e}", file=sys.stderr)
        return 2
    print(json.dumps(profile, indent=2))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="collabdesk",
                                 description="Creator brand-deal backend")
    ap.add_argument("--db", help="database path (default ~/.collabdesk/collabdesk.db)")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("demo", help="seed demo data")
    p = sub.add_parser("import", help="import YouTube/Instagram stats CSV "
                                     "into the profile")
    p.add_argument("src", help="CSV file path, or - for stdin")
    p.add_argument("--platform", help="youtube or instagram (auto-detected "
                                      "from the file when omitted)")
    p = sub.add_parser("profile")
    p.add_argument("action", choices=["set", "show", "import"])
    p.add_argument("file", nargs="?", help="CSV file for 'profile import'")
    for f in ("name handle platform niche email upi_id gstin city bio").split():
        p.add_argument(f"--{f.replace('_', '-')}")
    p.add_argument("--followers", type=int); p.add_argument("--avg-views", type=int)
    p.add_argument("--engagement-rate", type=float)

    p = sub.add_parser("brand"); p.add_argument("action", choices=["add", "list"])
    p.add_argument("name", nargs="?"); p.add_argument("--contact", default="")
    p.add_argument("--email", default="")

    p = sub.add_parser("deal")
    p.add_argument("action", choices=["add", "list", "move", "note"])
    p.add_argument("arg", nargs="?"); p.add_argument("arg2", nargs="?")
    p.add_argument("--brand", type=int); p.add_argument("--amount", type=int, default=0)
    p.add_argument("--stage", default="inbound", choices=STAGES)
    p.add_argument("--deadline")

    p = sub.add_parser("deliverable")
    p.add_argument("action", choices=["add", "list", "done"])
    p.add_argument("deal_id", type=int, nargs="?")
    p.add_argument("--kind", default="integration_60s", choices=DELIVERABLES)
    p.add_argument("--due"); p.add_argument("--link", default="")

    p = sub.add_parser("invoice")
    p.add_argument("action", choices=["create", "list", "paid", "html"])
    p.add_argument("id", type=int, nargs="?")
    p.add_argument("--amount", type=int); p.add_argument("--gst", type=float, default=18)
    p.add_argument("--due"); p.add_argument("--out", default="invoice.html")

    p = sub.add_parser("rate", help="estimate a sponsorship rate")
    p.add_argument("--followers", type=int, default=0)
    p.add_argument("--avg-views", type=int, default=0)
    p.add_argument("--engagement", type=float, default=0)
    p.add_argument("--niche", default="general", choices=NICHES)
    p.add_argument("--deliverable", default="integration_60s", choices=DELIVERABLES)

    p = sub.add_parser("mediakit"); p.add_argument("--out", default="mediakit.html")
    sub.add_parser("stats")
    p = sub.add_parser("export"); p.add_argument("--format", choices=["json", "csv"],
                                                 default="json")
    p.add_argument("--out", default="-")
    p = sub.add_parser("backup", help="copy database to a file")
    p.add_argument("--out", default="collabdesk-backup.db")
    p = sub.add_parser("restore", help="restore database from backup file")
    p.add_argument("src")
    p = sub.add_parser("serve"); p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1")

    a = ap.parse_args(argv)
    db = DB(a.db)
    try:
        if a.cmd == "demo":
            seed_demo(db)
        elif a.cmd == "import":
            return _do_import(db, a.src, a.platform)
        elif a.cmd == "profile":
            if a.action == "import":
                if not a.file:
                    print("import failed: profile import needs a CSV file",
                          file=sys.stderr); return 2
                return _do_import(db, a.file, a.platform)
            elif a.action == "show":
                print(json.dumps(db.profile(), indent=2))
            else:
                kw = {k: v for k, v in vars(a).items()
                      if k in ("name handle platform niche followers avg_views "
                               "engagement_rate email upi_id gstin city bio").split()
                      and v is not None}
                print(json.dumps(db.set_profile(**kw), indent=2))
        elif a.cmd == "brand":
            if a.action == "add":
                print("brand id:", db.add_brand(a.name, a.contact, a.email))
            else:
                _print_rows(db.brands(), ["id", "name", "contact", "email"])
        elif a.cmd == "deal":
            if a.action == "add":
                print("deal id:", db.add_deal(a.brand, a.arg, a.amount,
                                              a.stage, a.deadline))
            elif a.action == "list":
                _print_rows(db.deals(), ["id", "brand", "title", "stage",
                                         "amount", "deadline"])
            elif a.action == "move":
                db.move_deal(int(a.arg), a.arg2); print("moved")
            elif a.action == "note":
                db.add_note(int(a.arg), a.arg2); print("noted")
        elif a.cmd == "deliverable":
            if a.action == "add":
                print("deliverable id:",
                      db.add_deliverable(a.deal_id, a.kind, "", a.due))
            elif a.action == "list":
                _print_rows(db.deliverables(a.deal_id),
                            ["id", "kind", "due", "status", "link"])
            else:
                db.complete_deliverable(a.deal_id, a.link); print("done")
        elif a.cmd == "invoice":
            if a.action == "create":
                inv = db.create_invoice(a.id, a.amount, a.gst, a.due)
                print(json.dumps(inv, indent=2))
            elif a.action == "list":
                _print_rows(db.invoices(), ["id", "number", "brand", "amount",
                                            "status", "due"])
            elif a.action == "paid":
                db.mark_paid(a.id); print("paid")
            else:
                inv = next(i for i in db.invoices() if i["id"] == a.id)
                open(a.out, "w").write(invoice_html(db.profile(),
                                                    db.deal(inv["deal_id"]), inv))
                print("wrote", a.out)
        elif a.cmd == "rate":
            prof = db.profile()
            r = estimate_rate(a.followers or prof.get("followers", 0),
                              a.avg_views or prof.get("avg_views", 0),
                              a.engagement or prof.get("engagement_rate", 0),
                              a.niche if a.niche != "general"
                              else prof.get("niche", "general"), a.deliverable)
            print(f"₹{r['low']:,} – ₹{r['fair']:,} – ₹{r['high']:,}\n{r['basis']}")
        elif a.cmd == "mediakit":
            open(a.out, "w").write(mediakit_html(db.profile(),
                                                 rate_card(db.profile())))
            print("wrote", a.out)
        elif a.cmd == "stats":
            s = stats(db)
            print(f"Open pipeline: ₹{s['open_pipeline_value']:,}")
            print(f"Paid total:    ₹{s['paid_total']:,}")
            print(f"Unpaid:        ₹{s['unpaid_total']:,} "
                  f"({len(s['unpaid_invoices'])} invoices)")
            print(f"Win rate:      {s['win_rate_pct']}")
            print(f"Overdue deliverables: {len(s['overdue_deliverables'])}")
            for k, v in s["by_stage"].items():
                print(f"  {k}: {v['count']} deals, ₹{v['value']:,}")
        elif a.cmd == "export":
            data = {"profile": db.profile(), "brands": db.brands(),
                    "deals": db.deals(), "invoices": db.invoices()}
            if a.format == "json":
                out = json.dumps(data, indent=2)
            else:
                buf = io.StringIO(); w = csv.DictWriter(
                    buf, fieldnames=["id", "brand", "title", "stage", "amount",
                                     "deadline"])
                w.writeheader()
                for d in data["deals"]:
                    w.writerow({k: d.get(k) for k in w.fieldnames})
                out = buf.getvalue()
            if a.out == "-":
                print(out)
            else:
                open(a.out, "w").write(out); print("wrote", a.out)
        elif a.cmd == "backup":
            import shutil; db.conn.commit(); shutil.copy(db.path, a.out)
            print("backup written:", a.out)
        elif a.cmd == "restore":
            import shutil; db.close(); shutil.copy(a.src, db.path)
            print("restored from", a.src); return 0
        elif a.cmd == "serve":
            from .server import serve
            serve(db, a.host, a.port)
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
