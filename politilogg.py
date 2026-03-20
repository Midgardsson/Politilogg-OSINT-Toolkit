#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════╗
║  politilogg — Midgardsson OSINT Kit                         ║
║  Norwegian Police Operational Log (geo-intelligence)        ║
║  Source: api.politiet.no/politiloggen/v1/atom               ║
║  Licence: NLOD 2.0 — public data, no registration needed    ║
╚══════════════════════════════════════════════════════════════╝

The Politiloggen is the Norwegian Police's public operational log —
real-time incident feed covering all 12 police districts.
Data is published under the Norwegian Licence for Open Government Data (NLOD 2.0).

Usage:
    python3 politilogg.py --oslo
    python3 politilogg.py --oslo --hours 48
    python3 politilogg.py --troms --keyword "narkotika"
    python3 politilogg.py --all --hours 6
    python3 politilogg.py --oslo --json
"""

import asyncio
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

import httpx
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box

console = Console()
UA = "MidgardsonOSINT/2.0 (https://midgardsson.com) python-httpx"

# ── Police districts ──────────────────────────────────────────
POLITIDISTRIKT = {
    "oslo":       "Oslo",
    "east":       "Øst",
    "innlandet":  "Innlandet",
    "southeast":  "SørØst",
    "agder":      "Agder",
    "southwest":  "SørVest",
    "west":       "Vest",
    "møre":       "MøreOgRomsdal",
    "trøndelag":  "Trøndelag",
    "nordland":   "Nordland",
    "troms":      "Troms",
    "finnmark":   "Finnmark",
}

DISTRICT_LABELS = {k: v for k, v in POLITIDISTRIKT.items()}

# Category colour mapping for terminal output
CAT_COLORS = {
    "vold":       "red",
    "drap":       "red bold",
    "ran":        "red",
    "narkotika":  "yellow",
    "tyveri":     "yellow",
    "innbrudd":   "yellow",
    "trafikk":    "cyan",
    "ulykke":     "cyan",
    "brann":      "orange3",
    "redning":    "orange3",
}


# ═══════════════════════════════════════════════════════════════
# MODULE: FETCH
# ═══════════════════════════════════════════════════════════════

async def fetch_politilogg(
    district: str = "oslo",
    hours: int = 24,
    limit: int = 50,
    keyword: str = "",
) -> list:
    """Fetch Politiloggen Atom feed for a given police district.

    The /messages endpoint does not filter by district and caps at 10 entries.
    The /atom endpoint supports districts= filtering and returns more events.
    Format: XML/Atom, parsed with xml.etree.ElementTree.
    """
    since_dt      = datetime.now(timezone.utc) - timedelta(hours=hours)
    district_name = POLITIDISTRIKT.get(district.lower(), "Oslo")
    base          = "https://api.politiet.no/politiloggen/v1/atom"
    params        = {"districts": district_name}
    ATOM_NS       = "http://www.w3.org/2005/Atom"

    results = []
    try:
        async with httpx.AsyncClient(timeout=15, headers={
            "User-Agent": UA,
            "Accept": "application/atom+xml, application/xml, */*",
        }) as cl:
            r = await cl.get(base, params=params)
            if r.status_code != 200:
                return [{"error": f"HTTP {r.status_code}", "raw": r.text[:300]}]

            root = ET.fromstring(r.text)

            for entry in root.findall(f"{{{ATOM_NS}}}entry"):

                # Timestamp: published
                raw_time = ""
                pub_el = entry.find(f"{{{ATOM_NS}}}published")
                if pub_el is not None and pub_el.text:
                    raw_time = pub_el.text.strip()

                upd_el = entry.find(f"{{{ATOM_NS}}}updated")
                raw_updated = upd_el.text.strip() if upd_el is not None and upd_el.text else raw_time

                # Time filter
                if raw_time:
                    try:
                        msg_dt = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
                        if msg_dt < since_dt:
                            continue
                    except (ValueError, TypeError):
                        pass

                # Title and body text
                title_el   = entry.find(f"{{{ATOM_NS}}}title")
                content_el = entry.find(f"{{{ATOM_NS}}}content")
                title = title_el.text.strip()   if title_el   is not None and title_el.text   else ""
                text  = content_el.text.strip() if content_el is not None and content_el.text else ""

                # Link
                link_el = entry.find(f"{{{ATOM_NS}}}link[@rel='alternate']")
                url = link_el.get("href", "") if link_el is not None else ""

                # Categories: district, municipality, category
                cats = {c.get("label"): c.get("term") for c in entry.findall(f"{{{ATOM_NS}}}category")}
                entry_district = cats.get("district", "")
                municipality   = cats.get("municipality", "")
                category       = cats.get("category", "")

                # ID from URL
                id_el    = entry.find(f"{{{ATOM_NS}}}id")
                entry_id = id_el.text.split("/")[-2] if id_el is not None and id_el.text else ""

                rec = {
                    "id":           entry_id,
                    "time":         raw_time[:16],
                    "updated":      raw_updated[:16],
                    "district":     entry_district,
                    "municipality": municipality,
                    "category":     category,
                    "title":        title,
                    "text":         text,
                    "url":          url,
                }

                # Keyword filter
                if keyword and keyword.lower() not in text.lower() and keyword.lower() not in title.lower():
                    continue

                results.append(rec)

                if len(results) >= limit:
                    break

    except Exception as e:
        import traceback
        return [{"error": str(e), "trace": traceback.format_exc()}]

    return results


async def fetch_all_districts(
    hours: int = 24,
    limit_per_district: int = 10,
    keyword: str = "",
) -> dict:
    """Fetch all districts in parallel. Returns dict keyed by district."""
    tasks = {
        district: fetch_politilogg(district, hours, limit_per_district, keyword)
        for district in POLITIDISTRIKT
    }
    results_raw = await asyncio.gather(*tasks.values(), return_exceptions=True)
    return {k: (v if not isinstance(v, Exception) else []) for k, v in zip(tasks.keys(), results_raw)}


# ═══════════════════════════════════════════════════════════════
# MODULE: OUTPUT
# ═══════════════════════════════════════════════════════════════

def print_results(results: list, district: str, hours: int, keyword: str = ""):
    district_label = POLITIDISTRIKT.get(district.lower(), district.upper())
    kw_info = f" | Filter: \"{keyword}\"" if keyword else ""
    console.print()
    console.rule(f"[cyan]⚑ Politiloggen — {district_label} — last {hours}h{kw_info}[/]")

    if not results:
        console.print("  [dim]No results.[/]")
        return

    if "error" in results[0]:
        console.print(f"  [red]Error: {results[0]['error']}[/]")
        if "raw" in results[0]:
            console.print(f"  [dim]{results[0]['raw']}[/]")
        return

    t = Table("Time", "Category", "Location", "Incident",
              box=box.SIMPLE, border_style="dim",
              show_header=True, header_style="bold")
    t.columns[0].width = 17
    t.columns[1].width = 18
    t.columns[2].width = 16
    t.columns[3].width = 58

    for msg in results:
        cat      = msg.get("category", "").lower()
        clr      = next((v for k, v in CAT_COLORS.items() if k in cat), "white")
        location = msg.get("municipality", "") or msg.get("district", "")
        t.add_row(
            f"[dim]{msg['time']}[/]",
            f"[{clr}]{msg.get('category','?')[:18]}[/]",
            f"[dim]{location[:16]}[/]",
            msg.get("text", "")[:200],
        )

    console.print(t)
    console.print(f"  [dim]{len(results)} event(s) | Source: api.politiet.no (NLOD 2.0)[/]")
    console.print()


def print_all_results(all_results: dict, hours: int, keyword: str = ""):
    """Print summary across all districts."""
    total = sum(len(v) for v in all_results.values() if isinstance(v, list))
    console.print()
    console.rule(f"[cyan]⚑ Politiloggen — All districts — last {hours}h[/]")

    if total == 0:
        console.print("  [dim]No results across any district.[/]")
        return

    t = Table("Time", "District", "Category", "Location", "Incident",
              box=box.SIMPLE, border_style="dim",
              show_header=True, header_style="bold")
    t.columns[0].width = 17
    t.columns[1].width = 12
    t.columns[2].width = 16
    t.columns[3].width = 14
    t.columns[4].width = 52

    # Merge and sort by time
    merged = []
    for district, results in all_results.items():
        if not isinstance(results, list):
            continue
        for r in results:
            if "error" not in r:
                r["_district_key"] = district
                merged.append(r)
    merged.sort(key=lambda x: x.get("time",""), reverse=True)

    for msg in merged[:100]:
        cat      = msg.get("category", "").lower()
        clr      = next((v for k, v in CAT_COLORS.items() if k in cat), "white")
        location = msg.get("municipality", "") or msg.get("district", "")
        district_label = POLITIDISTRIKT.get(msg.get("_district_key",""), "")
        t.add_row(
            f"[dim]{msg['time']}[/]",
            f"[dim]{district_label[:12]}[/]",
            f"[{clr}]{msg.get('category','?')[:16]}[/]",
            f"[dim]{location[:14]}[/]",
            msg.get("text","")[:180],
        )

    console.print(t)
    console.print(f"  [dim]{total} event(s) total | Source: api.politiet.no (NLOD 2.0)[/]")
    console.print()


# ═══════════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="politilogg — Norwegian Police Operational Log OSINT",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Districts:
  --oslo        Oslo
  --east        Øst
  --innlandet   Innlandet
  --southeast   SørØst
  --agder       Agder
  --southwest   SørVest
  --west        Vest
  --trøndelag   Trøndelag
  --nordland    Nordland
  --troms       Troms
  --finnmark    Finnmark
  --all         All districts (parallel fetch)

Examples:
  python3 politilogg.py --oslo
  python3 politilogg.py --troms --hours 48
  python3 politilogg.py --oslo --keyword narkotika
  python3 politilogg.py --all --hours 6 --json
"""
    )

    # District flags
    for key in POLITIDISTRIKT:
        parser.add_argument(f"--{key}", action="store_true",
                            help=f"{POLITIDISTRIKT[key]} police district")
    parser.add_argument("--all",     action="store_true", help="All districts (parallel)")

    # Options
    parser.add_argument("--hours",   type=int, default=24,
                        help="Look-back window in hours (default: 24)")
    parser.add_argument("--limit",   type=int, default=50,
                        help="Max events per district (default: 50)")
    parser.add_argument("--keyword", type=str, default="",
                        help="Filter events containing this keyword")
    parser.add_argument("--output",  default="politilogg_report",
                        help="Output filename prefix for --json")
    parser.add_argument("--json",    action="store_true", help="JSON export")

    args = parser.parse_args()

    # Determine selected districts
    selected = [k for k in POLITIDISTRIKT if getattr(args, k, False)]

    if not selected and not args.all:
        parser.print_help()
        sys.exit(1)

    console.print(Panel(
        "[bold cyan]⚑ politilogg — Midgardsson OSINT Kit[/]\n"
        "[dim]Norwegian Police Operational Log · NLOD 2.0[/]\n"
        f"[dim]Look-back: {args.hours}h"
        + (f" | Filter: \"{args.keyword}\"" if args.keyword else "") + "[/]",
        border_style="cyan"
    ))

    async def run():
        if args.all:
            all_results = await fetch_all_districts(
                hours=args.hours,
                limit_per_district=args.limit,
                keyword=args.keyword,
            )
            print_all_results(all_results, args.hours, args.keyword)

            if args.json:
                from datetime import datetime as _dt
                json_path = f"{args.output}.json"
                report = {
                    "_meta": {
                        "tool":      "politilogg — Midgardsson OSINT Kit",
                        "generated": _dt.utcnow().isoformat() + "Z",
                        "query":     {"districts": "all", "hours": args.hours, "keyword": args.keyword},
                    },
                    "results": all_results,
                }
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=2, default=str)
                console.print(f"[dim]⬡ JSON saved: {json_path}[/]")

        else:
            for district in selected:
                results = await fetch_politilogg(
                    district=district,
                    hours=args.hours,
                    limit=args.limit,
                    keyword=args.keyword,
                )
                print_results(results, district, args.hours, args.keyword)

                if args.json:
                    from datetime import datetime as _dt
                    json_path = f"{args.output}_{district}.json"
                    report = {
                        "_meta": {
                            "tool":      "politilogg — Midgardsson OSINT Kit",
                            "generated": _dt.utcnow().isoformat() + "Z",
                            "query":     {
                                "district": POLITIDISTRIKT.get(district, district),
                                "hours":    args.hours,
                                "keyword":  args.keyword,
                            },
                        },
                        "results": results,
                    }
                    with open(json_path, "w", encoding="utf-8") as f:
                        json.dump(report, f, ensure_ascii=False, indent=2, default=str)
                    console.print(f"[dim]⬡ JSON saved: {json_path}[/]")

    asyncio.run(run())
    console.rule("[dim]Midgardsson Intelligence — For authorised research only.[/]")


if __name__ == "__main__":
    main()
