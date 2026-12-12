"""Import platform stats CSV exports into the profile. Stdlib csv only.

Accepts the exports creators already have instead of making them re-type
numbers:

- YouTube Studio analytics downloads (daily or per-content rows with
  Views / Subscribers / Likes / Comments / Shares columns).
- Instagram insights exports (rows with Followers / Reach or Impressions /
  Likes / Comments / Saves / Shares columns).
- A plain summary CSV with followers / avg_views / engagement_rate columns.

Semantics (see parse_stats_csv):
- followers: value from the latest row (by Date column when present,
  otherwise the last row) of a followers/subscribers total column.
  Explicit gained/lost columns are summed into a net change instead and
  applied to the current profile count by import_stats_csv.
- avg_views: mean of the views column (avg_views/views first, then the
  Instagram reach/impressions fallbacks).
- engagement_rate: mean of a direct engagement column when present,
  otherwise total interactions (likes+comments+shares+saves) divided by
  total views (or reach/impressions/followers) times 100.
"""
import csv
import io
import os
from datetime import datetime

_DATE_COLS = ("date", "day", "month", "period", "timestamp", "datetime")

_FOLLOWER_COLS = (
    "followers", "follower_count", "followers_count", "total_followers",
    "followers_total", "audience", "audience_count", "fan_count", "fans",
    "subscriber_count", "subscribers_count", "total_subscribers",
    "subscribers_total", "subscribers",
)
_VIEW_COLS = (
    "avg_views", "average_views", "avg_view_count", "average_view_count",
    "mean_views", "views_avg", "views", "view_count", "views_count",
    "video_views", "plays", "play_count", "video_plays", "total_views",
    "accounts_reached", "reach", "unique_viewers",
    "impressions", "impression_count", "total_impressions",
)
_ENGAGEMENT_COLS = (
    "engagement_rate", "engagement_rate_pct", "engagement", "engagement_pct",
    "er",
)
_INTERACTION_GROUPS = (
    ("likes", "like_count", "likes_count"),
    ("comments", "comment_count", "comments_count"),
    ("shares", "share_count", "shares_count"),
    ("saves", "save_count", "saved", "bookmarks"),
)
_GAINED_COLS = (
    "subscribers_gained", "gained_subscribers", "new_subscribers",
    "followers_gained", "gained_followers", "new_followers", "follower_gains",
)
_LOST_COLS = ("subscribers_lost", "lost_subscribers", "followers_lost")
_NET_CHANGE_COLS = (
    "net_followers", "followers_change", "net_subscribers",
    "subscriber_change", "subscribers_change", "followers_delta",
)
_KNOWN = set(_DATE_COLS + _FOLLOWER_COLS + _VIEW_COLS + _ENGAGEMENT_COLS
             + _GAINED_COLS + _LOST_COLS + _NET_CHANGE_COLS
             + tuple(c for g in _INTERACTION_GROUPS for c in g))
_YOUTUBE_HINTS = {
    "watch_time_hours", "watch_time", "ctr", "average_view_duration",
    "average_view_duration_seconds", "unique_viewers",
    "estimated_minutes_watched", "subscribers_gained", "subscribers_lost",
    "average_percentage_viewed",
}
_INSTAGRAM_HINTS = {"saves", "save_count", "accounts_reached",
                    "profile_visits", "profile_views", "profile_actions"}
_PLATFORM_CANON = {"youtube": "YouTube", "yt": "YouTube",
                   "instagram": "Instagram", "ig": "Instagram",
                   "insta": "Instagram"}
_SUFFIX_MULT = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
_MISSING = {"", "-", "--", "n/a", "na", "null", "none"}


def _norm_header(name):
    s = str(name or "").strip().lstrip("\ufeff").lower()
    out = []
    for ch in s:
        out.append(ch if ch.isalnum() else "_")
    return "_".join(t for t in "".join(out).split("_") if t)


def _num(value):
    """Parse a cell to float, tolerating commas, %, K/M suffixes, parens."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if s.lower() in _MISSING or s in ("—", "–"):
        return None
    negative = s.startswith("(") and s.endswith(")")
    if negative:
        s = s[1:-1].strip()
    mult = 1.0
    if s and s[-1].isalpha() and s[-1].lower() in _SUFFIX_MULT:
        mult = _SUFFIX_MULT[s[-1].lower()]
        s = s[:-1].strip()
    s = s.replace(",", "").replace("%", "").replace("₹", "").replace("$", "")
    s = s.replace(" ", "").strip("\"'")
    if not s or s.lower() in _MISSING:
        return None
    try:
        return -float(s) * mult if negative else float(s) * mult
    except ValueError:
        return None


def _date(value):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y",
                "%d %b %Y", "%d %B %Y", "%b %Y", "%B %Y", "%Y-%m"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _read_source(source):
    if hasattr(source, "read"):
        data = source.read()
    elif isinstance(source, (bytes, bytearray)):
        data = bytes(source)
    elif isinstance(source, os.PathLike) or (
            isinstance(source, str) and os.path.exists(source)) or (
            isinstance(source, str) and "\n" not in source
            and "," not in source and ";" not in source):
        # last case: a bare path that does not exist (open raises OSError)
        with open(source, newline="", encoding="utf-8-sig") as f:
            return f.read()
    else:
        data = str(source)
    if isinstance(data, (bytes, bytearray)):
        return bytes(data).decode("utf-8-sig", errors="replace")
    return data


def canonical_platform(platform):
    if not platform:
        return None
    p = str(platform).strip()
    return _PLATFORM_CANON.get(p.lower(), p)


def _pick(headers, candidates):
    for c in candidates:
        if c in headers:
            return c
    return None


def _series(rows, col):
    """[(row_index, date_or_None, value)] for numeric cells in col."""
    if not col:
        return []
    out = []
    for i, row in enumerate(rows):
        v = _num(row.get(col))
        if v is not None:
            out.append((i, _date(row.get("date")), v))
    return out


def parse_stats_csv(source, platform=None):
    """Parse a stats CSV export. Returns a dict with followers, avg_views,
    engagement_rate, followers_delta, platform and rows keys. Values are
    None when the export does not carry that stat. Raises ValueError when
    no recognizable stats are found."""
    text = _read_source(source)
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = ";" if ";" in first and "," not in first else ","
    raw = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter)
           if any(str(c).strip() for c in r)]
    header_at = None
    for i, row in enumerate(raw[:10]):
        if _KNOWN & {_norm_header(c) for c in row}:
            header_at = i
            break
    if header_at is None:
        raise ValueError(
            "no header row with recognized stats columns found "
            "(expected e.g. Views, Subscribers/Followers, Likes, ...)")
    headers = [_norm_header(c) for c in raw[header_at]]
    rows = []
    for cells in raw[header_at + 1:]:
        row = {}
        for h, c in zip(headers, cells):
            if h and h not in row:
                row[h] = c
        rows.append(row)
    if not rows:
        raise ValueError("stats CSV has a header but no data rows")

    date_col = _pick(headers, _DATE_COLS)
    if date_col and date_col != "date":
        for r in rows:  # _series looks up the "date" key
            r.setdefault("date", r.get(date_col))

    follower_col = _pick(headers, _FOLLOWER_COLS)
    followers = None
    f_series = _series(rows, follower_col)
    if f_series:
        dated = [(d, i, v) for i, d, v in f_series if d is not None]
        followers = int(round(max(dated)[2] if dated else f_series[-1][2]))

    delta = None
    gained = _series(rows, _pick(headers, _GAINED_COLS))
    lost = _series(rows, _pick(headers, _LOST_COLS))
    net = _series(rows, _pick(headers, _NET_CHANGE_COLS))
    if gained or lost:
        delta = int(round(sum(v for _, _, v in gained)
                          - sum(v for _, _, v in lost)))
    elif net:
        delta = int(round(sum(v for _, _, v in net)))
    if followers is not None:
        delta = None  # a total column wins over a change column

    view_col = _pick(headers, _VIEW_COLS)
    v_series = _series(rows, view_col)
    avg_views = int(round(sum(v for _, _, v in v_series) / len(v_series))) \
        if v_series else None

    engagement = None
    e_series = _series(rows, _pick(headers, _ENGAGEMENT_COLS))
    if e_series:
        engagement = round(sum(v for _, _, v in e_series) / len(e_series), 2)
    else:
        denom_col = view_col if v_series else follower_col
        denom_total = sum(v for _, _, v in _series(rows, denom_col))
        numer_total = 0.0
        numer_found = False
        for group in _INTERACTION_GROUPS:
            for _, _, v in _series(rows, _pick(headers, group)):
                numer_total += v
                numer_found = True
        if numer_found and denom_total > 0:
            engagement = round(100.0 * numer_total / denom_total, 2)

    detected = canonical_platform(platform)
    if not detected:
        hdr = set(headers)
        if hdr & _YOUTUBE_HINTS:
            detected = "YouTube"
        elif hdr & _INSTAGRAM_HINTS:
            detected = "Instagram"

    result = {"followers": followers, "avg_views": avg_views,
              "engagement_rate": engagement, "followers_delta": delta,
              "platform": detected, "rows": len(rows)}
    if followers is None and delta is None and avg_views is None \
            and engagement is None:
        raise ValueError(
            "no recognizable stats values found in CSV "
            "(looked for followers/subscribers, views/reach, engagement)")
    return result


# Friendly aliases so callers do not have to guess one exact name.
parse_csv_stats = parse_stats_csv
parse_stats = parse_stats_csv


def import_stats_csv(db, source, platform=None):
    """Parse source and update profile followers/avg_views/engagement_rate
    (and platform when known). Returns the updated profile dict."""
    parsed = parse_stats_csv(source, platform=platform)
    updates = {}
    if parsed["followers"] is not None:
        updates["followers"] = parsed["followers"]
    elif parsed["followers_delta"] is not None:
        current = db.profile().get("followers") or 0
        updates["followers"] = max(0, int(current) + parsed["followers_delta"])
    if parsed["avg_views"] is not None:
        updates["avg_views"] = parsed["avg_views"]
    if parsed["engagement_rate"] is not None:
        updates["engagement_rate"] = parsed["engagement_rate"]
    if parsed["platform"]:
        updates["platform"] = parsed["platform"]
    return db.set_profile(**updates)


import_csv_stats = import_stats_csv
import_profile_stats = import_stats_csv
