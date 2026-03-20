# ⚑ politilogg — Norwegian Police Operational Log

***Real-time Norwegian police incident feed — all 12 districts, keyword filtering, JSON export***

Part of the [Midgardsson OSINT Kit](https://github.com/Midgardsson). Fetches the Politiloggen Atom feed published by the Norwegian Police (Politiet) and renders it as a structured terminal table. Supports parallel fetching of all districts and optional keyword filtering for geo-intelligence use cases.

Data is published under the Norwegian Licence for Open Government Data (NLOD 2.0). No API key or registration required.

---

## Repository structure

```
politilogg/
└── politilogg.py        # Standalone CLI tool — no dependencies beyond httpx + rich
```

---

## politilogg.py — CLI tool

### Requirements

```bash
pip install httpx rich
```

Python 3.10+ required.

### Usage

```bash
# Single district — last 24h
python3 politilogg.py --oslo
python3 politilogg.py --troms
python3 politilogg.py --trøndelag

# Custom time window
python3 politilogg.py --oslo --hours 48
python3 politilogg.py --nordland --hours 6

# Keyword filter (searches title and body text)
python3 politilogg.py --oslo --keyword narkotika
python3 politilogg.py --troms --keyword "trafikkulykke"

# All districts in parallel
python3 politilogg.py --all --hours 6
python3 politilogg.py --all --keyword ran

# JSON export
python3 politilogg.py --oslo --json
python3 politilogg.py --all --hours 12 --json
```

### Districts

| Flag | Norwegian name | Region |
|------|---------------|--------|
| `--oslo` | Oslo | Capital |
| `--east` | Øst | Østfold, Romerike, Follo |
| `--innlandet` | Innlandet | Hedmark, Oppland |
| `--southeast` | SørØst | Vestfold, Telemark |
| `--agder` | Agder | Aust- and Vest-Agder |
| `--southwest` | SørVest | Rogaland, Dalane |
| `--west` | Vest | Hordaland, Bergen |
| `--møre` | MøreOgRomsdal | Møre og Romsdal |
| `--trøndelag` | Trøndelag | Trondheim area |
| `--nordland` | Nordland | Northern Norway |
| `--troms` | Troms | Tromsø area |
| `--finnmark` | Finnmark | Far north |

### How it works

The tool fetches the `/atom` endpoint at `api.politiet.no/politiloggen/v1/atom` with a `districts=` parameter. The feed is XML/Atom format, parsed with the stdlib `xml.etree.ElementTree` — no external XML dependency needed.

Each entry is filtered against the requested look-back window (`--hours`) using the `<published>` timestamp. Categories (`<category>`) carry district, municipality, and incident type as separate label/term pairs.

With `--all`, all 12 districts are fetched in parallel via `asyncio.gather` and merged into a single time-sorted table.

### Output

Terminal table via `rich` with colour-coded incident categories: violent crime in red, drug/theft offences in yellow, traffic/accident in cyan, fire/rescue in orange. Each row shows timestamp, category, municipality, and incident text.

JSON export (`--json`) writes one file per district or a single combined file for `--all`, including a `_meta` block with tool name, generation timestamp, and query parameters.

### Source

- API: `https://api.politiet.no/politiloggen/v1/atom`
- Licence: NLOD 2.0 (Norwegian Licence for Open Government Data)
- Documentation: politiet.no

---

## License

Code: MIT
Data: Norwegian Police (NLOD 2.0) — politiet.no
