#!/usr/bin/env python3
"""Refresh the local Magic: The Gathering Arena card database from the wiki.

The wiki page https://magicarena.fandom.com/wiki/Cards no longer holds the full
card list itself (it says the list "exceeded the maximum allowed size"). The
cards live on its subpages (Cards/A ... Cards/Z, Cards/Creature, set pages, and
so on), which are built from card tables. This script:

1. lists every "Cards/..." subpage with the MediaWiki API,
2. downloads each subpage's rendered HTML through the API, one request at a
   time with a pause between requests,
3. reads every card row (name, mana cost, type line, rules text, colors, set,
   rarity, link),
4. checks the result against Category:Cards, and
5. writes data/games/mtga_cards.json.gz.

Usage (from the project folder):
    python scripts/sync_mtga_cards.py
    python scripts/sync_mtga_cards.py --delay 1.0
"""

from __future__ import annotations

import argparse
import gzip
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

API_URL = "https://magicarena.fandom.com/api.php"
SOURCE_PAGE = "https://magicarena.fandom.com/wiki/Cards"
USER_AGENT = "GrokGameHelper-card-sync/1.0 (personal card database refresh; MediaWiki API)"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "games" / "mtga_cards.json.gz"

COLOR_BY_IMAGE = {
    "Color W.png": "W",
    "Color U.png": "U",
    "Color B.png": "B",
    "Color R.png": "R",
    "Color G.png": "G",
    "Color C.png": "C",
}
COLOR_NAMES = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green"}
RARITIES = ("Mythic Rare", "Rare", "Uncommon", "Common", "Basic Land", "Special")


class WikiClient:
    def __init__(self, delay: float = 0.6, timeout: float = 120.0) -> None:
        self.delay = max(0.0, delay)
        self.timeout = timeout
        self.requests = 0

    def get(self, params: dict[str, Any]) -> dict[str, Any]:
        query = dict(params)
        query.setdefault("format", "json")
        url = API_URL + "?" + urllib.parse.urlencode(query)
        last_error: Exception | None = None
        for attempt in range(5):
            if self.requests:
                time.sleep(self.delay)
            self.requests += 1
            try:
                request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.load(response)
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code in {429, 500, 502, 503, 504}:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                time.sleep(2.0 * (attempt + 1))
        raise RuntimeError(f"Wiki request failed: {last_error}")


def list_card_subpages(client: WikiClient) -> list[str]:
    titles: list[str] = []
    cont: dict[str, Any] = {}
    while True:
        data = client.get(
            {"action": "query", "list": "allpages", "apprefix": "Cards/", "aplimit": "500", **cont}
        )
        titles.extend(item["title"] for item in data.get("query", {}).get("allpages", []))
        if "continue" in data:
            cont = data["continue"]
        else:
            return titles


def category_members(client: WikiClient, category: str = "Cards") -> set[str]:
    titles: set[str] = set()
    cont: dict[str, Any] = {}
    while True:
        data = client.get(
            {
                "action": "query",
                "list": "categorymembers",
                "cmtitle": f"Category:{category}",
                "cmlimit": "500",
                **cont,
            }
        )
        titles.update(item["title"] for item in data.get("query", {}).get("categorymembers", []))
        if "continue" in data:
            cont = data["continue"]
        else:
            return titles


def rendered_html(client: WikiClient, title: str) -> str:
    data = client.get({"action": "parse", "page": title, "prop": "text", "redirects": "1"})
    return str(data.get("parse", {}).get("text", {}).get("*", "") or "")


def symbol_for_image(image_name: str | None, alt: str | None) -> str:
    name = (image_name or "").strip()
    if name in COLOR_BY_IMAGE:
        return "{" + COLOR_BY_IMAGE[name] + "}"
    match = re.fullmatch(r"C(\d+|X)\.png", name)
    if match:
        return "{" + match.group(1) + "}"
    match = re.fullmatch(r"([WUBRG])([WUBRG])\.svg", name)
    if match:
        return "{" + match.group(1) + "/" + match.group(2) + "}"
    if name == "Mana Tap.png":
        return "{T}"
    if name == "Energy.png":
        return "{E}"
    label = (alt or name).strip()
    return "{" + label + "}" if label else ""


class CardTableParser(HTMLParser):
    """Collect rows from tables with class CardRow, keeping mana symbols as text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[dict[str, Any]]] = []
        self._in_table = False
        self._table_depth = 0
        self._row: list[dict[str, Any]] | None = None
        self._cell: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {key: (value or "") for key, value in attrs}
        if tag == "table":
            if self._in_table:
                self._table_depth += 1
            elif "CardRow" in a.get("class", ""):
                self._in_table = True
                self._table_depth = 1
            return
        if not self._in_table:
            return
        if tag == "tr":
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell = {"parts": [], "links": [], "titles": []}
        elif self._cell is not None:
            if tag in {"br", "p"}:
                self._cell["parts"].append("\n")
            elif tag == "a" and a.get("href", "").startswith("/wiki/"):
                self._cell["links"].append({"href": a.get("href", ""), "title": a.get("title", ""), "class": a.get("class", "")})
            elif tag == "img":
                symbol = symbol_for_image(a.get("data-image-name"), a.get("alt"))
                if symbol:
                    self._cell["parts"].append(symbol)
            if tag in {"span", "img"} and a.get("title"):
                self._cell["titles"].append(a["title"])

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._in_table:
            self._table_depth -= 1
            if self._table_depth == 0:
                self._in_table = False
            return
        if not self._in_table:
            return
        if tag == "td" and self._cell is not None and self._row is not None:
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._in_table and self._cell is not None:
            self._cell["parts"].append(data)


def _clean_lines(text: str) -> list[str]:
    lines = []
    for line in text.replace("\xa0", " ").split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        lines.append(line)
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _split_set_rarity(title: str) -> tuple[str, str]:
    title = title.strip()
    for rarity in RARITIES:
        if title.endswith(" " + rarity):
            return title[: -len(rarity) - 1].strip(), rarity
    return title, ""


def parse_card_rows(page_html: str) -> list[dict[str, Any]]:
    parser = CardTableParser()
    parser.feed(page_html)
    cards: list[dict[str, Any]] = []
    for row in parser.rows:
        if len(row) < 2 or not row[1]["links"]:
            continue
        link = row[1]["links"][0]
        name = html.unescape(link["title"]).strip()
        if not name:
            continue
        text = "".join(row[1]["parts"])
        # Drop the leading card name; the rest starts with the mana cost symbols.
        stripped = text.lstrip()
        if stripped.startswith(name):
            text = stripped[len(name):]
        lines = _clean_lines(text)
        mana_cost = ""
        mana_value: int | None = None
        if lines:
            first = lines[0]
            symbols = re.findall(r"\{[^}]+\}", first)
            mana_cost = "".join(symbols)
            cmc = re.search(r"\((\d+)\)\s*$", first)
            if cmc:
                mana_value = int(cmc.group(1))
            lines = lines[1:]
        type_line = lines[0] if lines else ""
        rules_text = "\n".join(line for line in lines[1:] if line)
        colors = sorted({COLOR_BY_IMAGE.get("", "")} - {""})
        color_titles = [t for t in row[1]["titles"] if t in COLOR_NAMES.values()]
        colors = [code for code, label in COLOR_NAMES.items() if label in color_titles]
        set_name = ""
        rarity = ""
        if len(row) >= 3 and row[2]["titles"]:
            set_name, rarity = _split_set_rarity(row[2]["titles"][0])
        href = link["href"]
        cards.append(
            {
                "name": name,
                "mana_cost": mana_cost,
                "mana_value": mana_value,
                "type_line": type_line,
                "rules_text": rules_text,
                "colors": colors,
                "set": set_name,
                "rarity": rarity,
                "url": "https://magicarena.fandom.com" + href,
            }
        )
    return cards


def merge_card(existing: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    if existing is None:
        merged = dict(new)
        merged["sets"] = [new["set"]] if new.get("set") else []
        return merged
    if new.get("set") and new["set"] not in existing["sets"]:
        existing["sets"].append(new["set"])
    # Prefer the record that has set/rarity info and the longer rules text.
    if not existing.get("set") and new.get("set"):
        existing["set"] = new["set"]
        existing["rarity"] = new.get("rarity", "")
    if len(new.get("rules_text") or "") > len(existing.get("rules_text") or ""):
        existing["rules_text"] = new["rules_text"]
    for key in ("mana_cost", "type_line"):
        if not existing.get(key) and new.get(key):
            existing[key] = new[key]
    if existing.get("mana_value") is None and new.get("mana_value") is not None:
        existing["mana_value"] = new["mana_value"]
    if not existing.get("colors") and new.get("colors"):
        existing["colors"] = new["colors"]
    return existing


def build_database(delay: float = 0.6, verbose: bool = True) -> dict[str, Any]:
    client = WikiClient(delay=delay)
    subpages = list_card_subpages(client)
    if verbose:
        print(f"Found {len(subpages)} Cards/ subpages.")
    cards: dict[str, dict[str, Any]] = {}
    pages_with_cards = 0
    for index, title in enumerate(subpages, start=1):
        page_html = rendered_html(client, title)
        rows = parse_card_rows(page_html)
        if rows:
            pages_with_cards += 1
        for card in rows:
            cards[card["name"]] = merge_card(cards.get(card["name"]), card)
        if verbose:
            print(f"[{index}/{len(subpages)}] {title}: {len(rows)} rows, {len(cards)} unique cards so far")
    category = category_members(client, "Cards")
    for name, card in cards.items():
        card["sets"] = sorted(card.get("sets") or [])
        card["in_cards_category"] = name in category
    ordered = [cards[name] for name in sorted(cards, key=str.lower)]
    missing = sorted(category - set(cards))
    return {
        "source": SOURCE_PAGE,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "subpages_read": len(subpages),
        "subpages_with_card_tables": pages_with_cards,
        "category_cards_count": len(category),
        "category_cards_missing": missing,
        "count": len(ordered),
        "cards": ordered,
        "requests": client.requests,
    }


def write_database(database: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(database, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if output.suffix == ".gz":
        with gzip.GzipFile(filename=str(output), mode="wb", compresslevel=9, mtime=0) as handle:
            handle.write(payload)
    else:
        output.write_bytes(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh the MTG Arena card database from magicarena.fandom.com.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Where to write the database (.json or .json.gz).")
    parser.add_argument("--delay", type=float, default=0.6, help="Seconds to wait between wiki requests (default 0.6).")
    args = parser.parse_args(argv)
    database = build_database(delay=args.delay)
    write_database(database, args.output)
    print(
        f"Saved {database['count']} cards to {args.output} "
        f"(Category:Cards has {database['category_cards_count']}; "
        f"missing from the pull: {len(database['category_cards_missing'])})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
