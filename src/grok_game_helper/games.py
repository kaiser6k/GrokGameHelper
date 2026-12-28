"""Game profiles and the local Magic: The Gathering Arena card index."""

from __future__ import annotations

import difflib
import gzip
import json
import re
import sys
import threading
import time
import unicodedata
from bisect import bisect_left
from pathlib import Path
from typing import Any

from grok_game_helper.paths import app_dir, resource_root

MTGA_ID = "mtga"
MTGA_LABEL = "MTGA"
MTGA_NAME = "Magic: The Gathering Arena"
MTGA_PROCESS_NAMES = {"mtga.exe", "mtga"}
MTGA_TITLE_MARKERS = ("magic: the gathering arena", "magic the gathering arena", "mtga")

CARD_DB_RELATIVE = Path("data") / "games" / "mtga_cards.json.gz"

# Card names that are also ordinary English words. They only count as a mention
# when the question capitalizes them or puts them in quotes.
COMMON_WORD_NAMES = {
    "abandon", "absorb", "authority", "believe", "chance", "cooperate", "dawn", "despair",
    "dust", "earth", "fame", "feed", "fight", "finish", "lead", "market", "memory", "mind",
    "oblivion", "return", "rib", "ribs", "shock", "stomp", "survive", "threat", "victory",
    "opt", "negate", "consider", "duress", "divination", "unsummon", "disperse", "cancel",
    "essence", "explore", "giant", "growth", "plains", "island", "swamp", "mountain", "forest",
    "pacifism", "murder", "terror", "fear", "rage", "fury", "wrath", "honor", "glory",
}


def normalize_name(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("\u2019", "'").replace("\u2018", "'").lower()
    text = re.sub(r"[^a-z0-9'+/ -]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def get_foreground_process_name() -> str:
    """Return the executable name of the foreground window's process (Windows)."""
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        process_query_limited_information = 0x1000
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid.value)
        if not handle:
            return ""
        try:
            size = wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return ""
            return Path(buffer.value).name
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return ""


def detect_game(window_title: str = "", process_name: str = "") -> dict[str, str] | None:
    """Return the detected game profile, or None."""
    process = (process_name or "").strip().lower()
    title = (window_title or "").strip().lower()
    if process in MTGA_PROCESS_NAMES:
        return {"id": MTGA_ID, "label": MTGA_LABEL, "name": MTGA_NAME, "matched_by": "process"}
    if title == "mtga" or any(marker in title for marker in MTGA_TITLE_MARKERS[:2]):
        return {"id": MTGA_ID, "label": MTGA_LABEL, "name": MTGA_NAME, "matched_by": "title"}
    if re.search(r"\bmtga\b", title):
        return {"id": MTGA_ID, "label": MTGA_LABEL, "name": MTGA_NAME, "matched_by": "title"}
    return None


def card_database_candidates(root: Path | None = None) -> list[Path]:
    bases = [root or app_dir(), resource_root(), app_dir()]
    names = [CARD_DB_RELATIVE, CARD_DB_RELATIVE.with_suffix("")]  # .json.gz, then .json
    candidates = [base / name for base in bases for name in names]
    unique: list[Path] = []
    for path in candidates:
        if path not in unique:
            unique.append(path)
    return unique


def load_card_database(root: Path | None = None) -> dict[str, Any]:
    for path in card_database_candidates(root):
        if not path.is_file():
            continue
        try:
            if path.suffix == ".gz":
                with gzip.open(path, "rt", encoding="utf-8") as handle:
                    data = json.load(handle)
            else:
                data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("cards"), list):
                data["_path"] = str(path)
                return data
        except (OSError, json.JSONDecodeError):
            continue
    return {"cards": [], "count": 0}


def card_summary(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": card.get("name", ""),
        "mana_cost": card.get("mana_cost", ""),
        "mana_value": card.get("mana_value"),
        "type_line": card.get("type_line", ""),
        "rules_text": card.get("rules_text", ""),
        "colors": list(card.get("colors") or []),
        "set": card.get("set", ""),
        "rarity": card.get("rarity", ""),
        "url": card.get("url", ""),
    }


class CardIndex:
    """In-memory MTG Arena card index with exact, prefix, substring, and fuzzy lookup."""

    def __init__(self, cards: list[dict[str, Any]] | None = None, meta: dict[str, Any] | None = None) -> None:
        self.cards: list[dict[str, Any]] = list(cards or [])
        self.meta = dict(meta or {})
        self.by_norm: dict[str, dict[str, Any]] = {}
        for card in self.cards:
            norm = normalize_name(str(card.get("name", "")))
            if norm and norm not in self.by_norm:
                self.by_norm[norm] = card
            # Split and double-faced cards: also index each face name.
            for face in re.split(r"\s*//\s*", str(card.get("name", ""))):
                face_norm = normalize_name(face)
                if face_norm and face_norm not in self.by_norm:
                    self.by_norm[face_norm] = card
        self.sorted_norms = sorted(self.by_norm)
        # Mention search: longest names first so "Llanowar Elves" wins over "Elves".
        self._mention_norms = sorted(
            (n for n in self.by_norm if len(n) >= 3),
            key=len,
            reverse=True,
        )
        self._first_word: dict[str, list[str]] = {}
        for norm in self._mention_norms:
            self._first_word.setdefault(norm.split(" ", 1)[0], []).append(norm)

    def __len__(self) -> int:
        return len(self.cards)

    def exact(self, name: str) -> dict[str, Any] | None:
        return self.by_norm.get(normalize_name(name))

    def prefix(self, text: str, limit: int = 10) -> list[dict[str, Any]]:
        norm = normalize_name(text)
        if not norm:
            return []
        start = bisect_left(self.sorted_norms, norm)
        found: list[dict[str, Any]] = []
        seen: set[int] = set()
        for candidate in self.sorted_norms[start:]:
            if not candidate.startswith(norm):
                break
            card = self.by_norm[candidate]
            if id(card) not in seen:
                seen.add(id(card))
                found.append(card)
            if len(found) >= limit:
                break
        return found

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Exact match first, then prefix, then substring, then fuzzy matches."""
        limit = max(1, min(int(limit or 10), 50))
        norm = normalize_name(query)
        if not norm:
            return []
        results: list[dict[str, Any]] = []
        seen: set[int] = set()

        def add(card: dict[str, Any] | None) -> None:
            if card is not None and id(card) not in seen and len(results) < limit:
                seen.add(id(card))
                results.append(card)

        add(self.by_norm.get(norm))
        for card in self.prefix(norm, limit):
            add(card)
        if len(results) < limit:
            for candidate in self.sorted_norms:
                if norm in candidate:
                    add(self.by_norm[candidate])
                if len(results) >= limit:
                    break
        # Fuzzy matching is the slow step (a few ms), so only use it when
        # exact, prefix, and substring search found nothing.
        if not results and len(norm) >= 3:
            pool = self._fuzzy_pool(norm)
            for candidate in difflib.get_close_matches(norm, pool, n=limit, cutoff=0.7):
                add(self.by_norm[candidate])
        return results

    def _fuzzy_pool(self, norm: str) -> list[str]:
        first = norm[:1]
        pool = [n for n in self.sorted_norms if n[:1] == first and abs(len(n) - len(norm)) <= 4]
        return pool or self.sorted_norms

    def find_mentions(self, question: str, limit: int = 6) -> list[dict[str, Any]]:
        """Find card names mentioned in a question."""
        raw = question or ""
        norm_question = normalize_name(raw)
        if not norm_question:
            return []
        quoted = {normalize_name(q) for q in re.findall(r"[\"\u201c]([^\"\u201d]+)[\"\u201d]", raw)}
        words = norm_question.split(" ")
        # Map normalized word positions back to the original capitalization.
        raw_words = re.findall(r"[\w'+/\u2019-]+", raw)
        found: list[tuple[int, dict[str, Any]]] = []
        seen: set[int] = set()
        taken = [False] * len(words)
        for index, word in enumerate(words):
            for norm in self._first_word.get(word, []):
                parts = norm.split(" ")
                end = index + len(parts)
                if end > len(words) or words[index:end] != parts or any(taken[index:end]):
                    continue
                card = self.by_norm[norm]
                if id(card) in seen:
                    continue
                if self._needs_capital(norm, parts):
                    capitalized = any(
                        w[:1].isupper() for w in raw_words if normalize_name(w) in parts
                    )
                    if not capitalized and norm not in quoted and norm_question != norm:
                        continue
                seen.add(id(card))
                for i in range(index, end):
                    taken[i] = True
                found.append((index, card))
                break
            if len(found) >= limit:
                break
        return [card for _index, card in sorted(found, key=lambda item: item[0])]

    @staticmethod
    def _needs_capital(norm: str, parts: list[str]) -> bool:
        if len(parts) > 1:
            return False
        return len(norm) <= 4 or norm in COMMON_WORD_NAMES


_index_lock = threading.Lock()
_index: CardIndex | None = None


def get_card_index(root: Path | None = None) -> CardIndex:
    global _index
    with _index_lock:
        if _index is None:
            data = load_card_database(root)
            meta = {key: value for key, value in data.items() if key != "cards"}
            _index = CardIndex(data.get("cards") or [], meta)
        return _index


def reset_card_index() -> None:
    global _index
    with _index_lock:
        _index = None


def timed_search(index: CardIndex, query: str, limit: int = 10) -> tuple[list[dict[str, Any]], float]:
    start = time.perf_counter()
    results = index.search(query, limit)
    return results, (time.perf_counter() - start) * 1000.0
