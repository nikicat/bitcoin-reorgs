#!/usr/bin/env python3
"""
Find Bitcoin reorgs of depth 2+ from the bitcoin-data/stale-blocks dataset.

A stale block at height H means there was a fork at that height.
Stale blocks at consecutive heights (e.g., H, H+1) indicate a reorg of
depth >= 2 — the competing chain persisted for multiple blocks.

Outputs both a console summary and an index.html for GitHub Pages.
"""

import csv
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

URL = "https://raw.githubusercontent.com/bitcoin-data/stale-blocks/master/stale-blocks.csv"

# Known context for notable reorgs (from BitMEX research, news, etc.)
KNOWN_CONTEXT = {
    478559: {
        "note": "Bitcoin Cash fork — BCH blocks seen as stale by BTC nodes",
        "link": "https://blog.bitmex.com/bitcoins-consensus-forks/",
    },
    656477: {
        "note": "Natural 2-block reorg",
    },
    788686: {
        "note": "Natural 2-block reorg",
    },
    941881: {
        "note": "Foundry USA vs AntPool/ViaBTC mining race",
        "link": "https://www.coindesk.com/tech/2026/03/24/bitcoin-s-mining-concentration-just-showed-up-in-a-rare-2-block-reorg",
    },
}

# Major reorgs not in the stale-blocks dataset (pre-dataset or from consensus bugs)
HISTORICAL_REORGS = [
    {
        "date": "2010-08-15",
        "heights": "74,638",
        "depth": 51,
        "note": "Value overflow bug — 184 billion BTC created, fixed in 0.3.10",
        "link": "https://www.bitmex.com/blog/a-complete-history-of-bitcoins-consensus-forks-2022-update",
    },
    {
        "date": "2013-03-11",
        "heights": "225,430+",
        "depth": 24,
        "note": "BDB→LevelDB migration — accidental hard fork from database lock limits",
        "link": "https://www.bitmex.com/blog/a-complete-history-of-bitcoins-consensus-forks-2022-update",
    },
    {
        "date": "2015-07-04",
        "heights": "~363,731+",
        "depth": 6,
        "note": "BIP66 activation — miners falsely signaled support (SPY mining)",
        "link": "https://www.bitmex.com/blog/a-complete-history-of-bitcoins-consensus-forks-2022-update",
    },
]


def download_csv():
    print("Downloading stale-blocks.csv ...", file=sys.stderr)
    with urllib.request.urlopen(URL) as resp:
        return resp.read().decode()


def parse_header_timestamp(header_hex):
    """Extract timestamp from an 80-byte block header (bytes 68-71, little-endian)."""
    if not header_hex or len(header_hex) < 160:
        return None
    try:
        ts_hex = header_hex[136:144]
        ts = int.from_bytes(bytes.fromhex(ts_hex), "little")
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    except Exception:
        return None


def find_reorgs(csv_text):
    reader = csv.DictReader(csv_text.strip().splitlines())
    blocks_by_height = defaultdict(list)
    for row in reader:
        h = int(row["height"])
        blocks_by_height[h].append({
            "height": h,
            "hash": row["hash"],
            "header": row.get("header", ""),
        })

    heights = sorted(blocks_by_height.keys())

    clusters = []
    current_cluster = [heights[0]]
    for i in range(1, len(heights)):
        if heights[i] == heights[i - 1] + 1:
            current_cluster.append(heights[i])
        else:
            if len(current_cluster) >= 2:
                clusters.append(current_cluster)
            current_cluster = [heights[i]]
    if len(current_cluster) >= 2:
        clusters.append(current_cluster)

    return clusters, blocks_by_height


def cluster_date(cluster, blocks_by_height):
    for h in cluster:
        for b in blocks_by_height[h]:
            ts = parse_header_timestamp(b["header"])
            if ts:
                return ts
    return None


def estimate_date_from_height(height):
    """Rough date estimate: genesis 2009-01-03, ~144 blocks/day."""
    genesis = datetime(2009, 1, 3, tzinfo=timezone.utc)
    days = height / 144
    from datetime import timedelta
    return genesis + timedelta(days=days)


def generate_html(clusters, blocks_by_height):
    total_stale = sum(len(v) for v in blocks_by_height.values())
    unique_heights = len(blocks_by_height)
    min_height = min(blocks_by_height.keys())
    max_height = max(blocks_by_height.keys())

    rows = []

    # Historical reorgs not in dataset
    for r in HISTORICAL_REORGS:
        note = r["note"]
        if r.get("link"):
            note += f' <a href="{r["link"]}">[source]</a>'
        # Extract numeric height for sorting
        height_num = int(r["heights"].replace(",", "").rstrip("+").lstrip("~"))
        rows.append({
            "date": r["date"],
            "heights": r["heights"],
            "depth": r["depth"],
            "note": note,
            "source": "historical",
            "sort_key": height_num,
        })

    # Reorgs from dataset
    for cluster in clusters:
        depth = len(cluster)
        min_h = cluster[0]
        max_h = cluster[-1]
        ts = cluster_date(cluster, blocks_by_height)

        if ts:
            date_str = ts.strftime("%Y-%m-%d")
        else:
            est = estimate_date_from_height(min_h)
            date_str = f"~{est.strftime('%Y-%m')} (est.)"

        ctx = KNOWN_CONTEXT.get(min_h, {})
        note = ctx.get("note", "Natural reorg")
        if ctx.get("link"):
            note += f' <a href="{ctx["link"]}">[source]</a>'

        heights_str = f"{min_h:,}–{max_h:,}"

        # Collect block details for expandable section
        block_details = []
        for h in cluster:
            for b in blocks_by_height[h]:
                t = parse_header_timestamp(b["header"])
                t_str = t.strftime("%Y-%m-%d %H:%M:%S UTC") if t else "no header data"
                block_details.append({
                    "height": h,
                    "hash": b["hash"],
                    "time": t_str,
                })

        rows.append({
            "date": date_str,
            "heights": heights_str,
            "depth": depth,
            "note": note,
            "source": "dataset",
            "sort_key": min_h,
            "details": block_details,
        })

    rows.sort(key=lambda r: r["sort_key"])

    # Build HTML table rows
    table_rows = ""
    for i, r in enumerate(rows, 1):
        source_badge = (
            '<span class="badge badge-historical">consensus bug</span>'
            if r["source"] == "historical"
            else '<span class="badge badge-dataset">stale-blocks dataset</span>'
        )

        depth_class = ""
        if r["depth"] >= 6:
            depth_class = " depth-high"
        elif r["depth"] >= 3:
            depth_class = " depth-med"

        details_html = ""
        if r.get("details"):
            detail_rows = ""
            for d in r["details"]:
                detail_rows += f"""<tr>
                    <td>{d["height"]:,}</td>
                    <td class="hash">{d["hash"]}</td>
                    <td>{d["time"]}</td>
                </tr>"""
            details_html = f"""
            <tr class="details-row" id="details-{i}">
                <td colspan="5">
                    <table class="details-table">
                        <thead><tr><th>Height</th><th>Stale Block Hash</th><th>Timestamp</th></tr></thead>
                        <tbody>{detail_rows}</tbody>
                    </table>
                </td>
            </tr>"""

        toggle = f' class="clickable" onclick="toggleDetails({i})"' if r.get("details") else ""

        table_rows += f"""
            <tr{toggle}>
                <td>{r["date"]}</td>
                <td>{r["heights"]}</td>
                <td class="{depth_class.strip()}">{r["depth"]}</td>
                <td>{r["note"]}</td>
                <td>{source_badge}</td>
            </tr>{details_html}"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bitcoin Reorgs of 2+ Blocks</title>
<style>
:root {{
    --bg: #0d1117;
    --surface: #161b22;
    --border: #30363d;
    --text: #e6edf3;
    --text-muted: #8b949e;
    --accent: #f7931a;
    --accent-dim: #f7931a33;
    --red: #f85149;
    --yellow: #d29922;
    --green: #3fb950;
}}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    padding: 2rem 1rem;
}}
.container {{
    max-width: 1100px;
    margin: 0 auto;
}}
h1 {{
    font-size: 1.75rem;
    margin-bottom: 0.25rem;
    color: var(--accent);
}}
.subtitle {{
    color: var(--text-muted);
    margin-bottom: 2rem;
    font-size: 0.95rem;
}}
.stats {{
    display: flex;
    gap: 1.5rem;
    margin-bottom: 2rem;
    flex-wrap: wrap;
}}
.stat {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem 1.5rem;
    min-width: 150px;
}}
.stat-value {{
    font-size: 1.5rem;
    font-weight: 700;
    color: var(--accent);
}}
.stat-label {{
    font-size: 0.8rem;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
}}
table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.9rem;
}}
th {{
    text-align: left;
    padding: 0.75rem 1rem;
    border-bottom: 2px solid var(--border);
    color: var(--text-muted);
    font-weight: 600;
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}}
td {{
    padding: 0.75rem 1rem;
    border-bottom: 1px solid var(--border);
}}
tr.clickable {{
    cursor: pointer;
}}
tr.clickable:hover {{
    background: var(--accent-dim);
}}
.depth-high {{ color: var(--red); font-weight: 700; }}
.depth-med {{ color: var(--yellow); font-weight: 600; }}
.badge {{
    display: inline-block;
    padding: 0.15rem 0.5rem;
    border-radius: 4px;
    font-size: 0.75rem;
    font-weight: 600;
}}
.badge-historical {{
    background: #f8514922;
    color: var(--red);
    border: 1px solid #f8514944;
}}
.badge-dataset {{
    background: #3fb95022;
    color: var(--green);
    border: 1px solid #3fb95044;
}}
.details-row {{
    display: none;
}}
.details-row.open {{
    display: table-row;
}}
.details-row td {{
    padding: 0.5rem 1rem 1rem;
    background: var(--surface);
}}
.details-table {{
    width: 100%;
    font-size: 0.8rem;
}}
.details-table th {{
    font-size: 0.7rem;
    padding: 0.4rem 0.75rem;
    border-bottom: 1px solid var(--border);
}}
.details-table td {{
    padding: 0.4rem 0.75rem;
    border-bottom: 1px solid var(--border);
}}
.hash {{
    font-family: "SF Mono", "Fira Code", monospace;
    font-size: 0.75rem;
    word-break: break-all;
}}
a {{ color: var(--accent); }}
.section-title {{
    font-size: 1.1rem;
    margin: 2rem 0 0.5rem;
    color: var(--text);
}}
.note {{
    color: var(--text-muted);
    font-size: 0.85rem;
    margin-bottom: 1.5rem;
}}
.methodology {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1.25rem 1.5rem;
    margin-top: 2rem;
    font-size: 0.85rem;
    color: var(--text-muted);
}}
.methodology h2 {{
    font-size: 0.95rem;
    color: var(--text);
    margin-bottom: 0.5rem;
}}
.methodology a {{
    color: var(--accent);
}}
footer {{
    margin-top: 2.5rem;
    padding-top: 1rem;
    border-top: 1px solid var(--border);
    font-size: 0.8rem;
    color: var(--text-muted);
}}
</style>
</head>
<body>
<div class="container">
    <h1>Bitcoin Reorgs: 2+ Blocks</h1>
    <p class="subtitle">Every known Bitcoin chain reorganization of depth 2 or more blocks.</p>

    <div class="stats">
        <div class="stat">
            <div class="stat-value">{len(rows)}</div>
            <div class="stat-label">Total 2+ block reorgs</div>
        </div>
        <div class="stat">
            <div class="stat-value">{total_stale:,}</div>
            <div class="stat-label">Stale blocks in dataset</div>
        </div>
        <div class="stat">
            <div class="stat-value">{unique_heights:,}</div>
            <div class="stat-label">Heights with stale blocks</div>
        </div>
        <div class="stat">
            <div class="stat-value">{min_height:,}–{max_height:,}</div>
            <div class="stat-label">Dataset range</div>
        </div>
    </div>

    <p class="note">Click rows from the stale-blocks dataset to expand stale block details.</p>

    <table>
        <thead>
            <tr>
                <th>Date</th>
                <th>Heights</th>
                <th>Depth</th>
                <th>Notes</th>
                <th>Source</th>
            </tr>
        </thead>
        <tbody>
            {table_rows}
        </tbody>
    </table>

    <div class="methodology">
        <h2>Methodology</h2>
        <p>Data from the <a href="https://github.com/bitcoin-data/stale-blocks">bitcoin-data/stale-blocks</a>
        dataset (CC0), which contains {total_stale:,} stale block headers observed by a monitoring node.
        Multi-block reorgs are identified by finding consecutive block heights that each have stale blocks —
        indicating the competing chain persisted across multiple blocks before being orphaned.</p>
        <p style="margin-top:0.5rem">Three major consensus-bug reorgs (2010, 2013, 2015) are included from
        <a href="https://www.bitmex.com/blog/a-complete-history-of-bitcoins-consensus-forks-2022-update">BitMEX Research</a>
        but are not present in the stale-blocks dataset.</p>
        <p style="margin-top:0.5rem">Reorg #11 (height 478,559, depth 18) is the Bitcoin Cash fork —
        BCH blocks appearing as stale tips to BTC nodes, not a true BTC chain reorg.</p>
        <p style="margin-top:0.5rem">This is not guaranteed to be exhaustive. The stale-blocks dataset depends on
        what a single monitoring node observed. Natural reorgs that resolved before propagating to that node
        would be missing.</p>
    </div>

    <footer>
        Generated {datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")} &middot;
        <a href="https://github.com/bitcoin-data/stale-blocks">Data source</a>
    </footer>
</div>
<script>
function toggleDetails(n) {{
    const row = document.getElementById("details-" + n);
    if (row) row.classList.toggle("open");
}}
</script>
</body>
</html>"""

    return html


def print_summary(clusters, blocks_by_height):
    total_stale = sum(len(v) for v in blocks_by_height.values())
    print(f"Total stale blocks in dataset: {total_stale}")
    print(f"Unique heights with stale blocks: {len(blocks_by_height)}")
    print()

    if not clusters:
        print("No reorgs of depth 2+ found.")
        return

    print(f"Reorgs of depth 2+ blocks: {len(clusters)} found\n")
    for i, cluster in enumerate(clusters, 1):
        depth = len(cluster)
        ts = cluster_date(cluster, blocks_by_height)
        date_str = ts.strftime("%Y-%m-%d %H:%M UTC") if ts else "unknown date"
        print(f"  #{i}: depth={depth}, heights {cluster[0]:,}–{cluster[-1]:,} ({date_str})")


def main():
    csv_text = download_csv()
    clusters, blocks_by_height = find_reorgs(csv_text)

    print_summary(clusters, blocks_by_height)

    html = generate_html(clusters, blocks_by_height)
    with open("index.html", "w") as f:
        f.write(html)
    print(f"\nWrote index.html", file=sys.stderr)


if __name__ == "__main__":
    main()
