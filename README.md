# CollabDesk

CollabDesk is an open-source, self-hosted brand-deal backend for creators who handle recurring brand work. It is a local system for pitches, contracts, deliverables, invoicing, and reporting. India-first in billing and payments, but usable anywhere.

It provides a media kit and rate card, a deal pipeline CRM, a deliverables tracker, GST and UPI invoicing, and basic analytics. You run it locally through a web dashboard and CLI. By design, it has zero dependencies: no cloud services, no platform APIs, and no third-party trackers. Your data stays on your machine, and you control backups, updates, and exports.

CollabDesk does not replace banking, platform insights, or legal advice. It gives creators a dependable place to organize brand partnerships, track commitments, issue invoices, and review performance from one self-contained setup.

## Why this exists

Brand deals are the main income for most mid-tier creators, yet the workflow is still DMs + Excel + screenshots. Hosted creator CRMs are US-centric, freemium-gated, and depend on platform APIs that keep getting paywalled. CollabDesk is the opposite: manual stats entry (survives any API change), India-first money rails (GST + UPI), and data you own in one SQLite file.

**Honest status:** v0.1.0, working end-to-end (CLI, dashboard, invoicing, analytics, tests), but young. Rate estimates are negotiation starting points from CPM ranges, not market guarantees. Invoices are billing documents, not tax advice — verify GST treatment with your CA.

## Features

- **Profile + media kit** — one-page HTML media kit with stats and rate card
- **CSV stats import**: import YouTube Studio / Instagram insights exports to update followers, avg views and engagement (see `examples/`)
- **Rate estimator** — CPM-based ranges by niche, deliverable, engagement
- **Deal pipeline** — inbound → negotiating → agreed → in production → delivered → invoiced → paid (or lost)
- **Deliverables tracker** — due dates, links, overdue detection
- **Invoicing** — GST breakdown (CGST/SGST or IGST), UPI payment link, printable HTML
- **Analytics** — open pipeline value, paid total, unpaid invoices, win rate, monthly revenue
- **Web dashboard + JSON API** — local only (`127.0.0.1`), no auth needed because it never leaves your machine; do not expose it to the internet
- **Backup / restore / export** — JSON + CSV, one-file database
- **Zero dependencies** — Python 3.9+ standard library only

## Quick start

```bash
git clone https://github.com/suraj2kumar22020-png/collabdesk
cd collabdesk
python3 -m collabdesk demo          # seed demo data
python3 -m collabdesk stats
python3 -m collabdesk serve         # dashboard at http://127.0.0.1:8765
```

## Usage

```bash
python3 -m collabdesk profile set --name "Your Name" --handle @you \
  --platform YouTube --niche tech --followers 250000 --avg-views 80000 \
  --engagement-rate 4.5 --upi-id you@upi --email hello@example.com
python3 -m collabdesk mediakit --out mediakit.html
python3 -m collabdesk import youtube_stats.csv   # or: profile import <file>, '-' for stdin
python3 -m collabdesk rate --deliverable dedicated_video
python3 -m collabdesk brand add "Acme Gadgets" --contact Priya --email priya@acme.example
python3 -m collabdesk deal add "60s integration" --brand 1 --amount 60000 --deadline 2026-12-20
python3 -m collabdesk deal move 1 negotiating
python3 -m collabdesk deliverable add 1 --kind integration_60s --due 2026-12-20
python3 -m collabdesk invoice create 1 --due 2027-01-05
python3 -m collabdesk invoice html 1 --out invoice.html
python3 -m collabdesk invoice paid 1
python3 -m collabdesk backup
```

Database: `~/.collabdesk/collabdesk.db` (override with `--db` or `COLLABDESK_DB`).
Sync story: keep the DB (or backups) in a folder you already sync (Drive/Dropbox/git) — CollabDesk itself never phones home. No telemetry, ever.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md). Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and the good-first-issue list.

## Licence

MIT.
