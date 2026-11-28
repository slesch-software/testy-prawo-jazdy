#!/usr/bin/env python3
"""Sprawdza stronę Ministerstwa Infrastruktury i pobiera nową bazę pytań, jeśli się zmieniła.

Uruchamiane codziennie przez GitHub Action (.github/workflows/aktualizacja.yml).
Zapisuje: data/pytania.json oraz data/meta.json (wersja, data, suma kontrolna, zmiany).
"""
import hashlib
import html
import json
import os
import re
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
from convert import convert  # noqa: E402

PAGE = "https://www.gov.pl/web/infrastruktura/prawo-jazdy"
BASE = "https://www.gov.pl"
META = "data/meta.json"
OUT = "data/pytania.json"
UA = {"User-Agent": "Mozilla/5.0 (aktualizator bazy pytan; kontakt: Slesch)"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def find_xlsx_link(page_html):
    """Szuka linku do pliku z katalogiem pytań (nazwa zawiera 'KATALOG' lub 'Baza pytań' i '.xlsx')."""
    for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page_html, re.S | re.I):
        href, inner = m.group(1), html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
        text = " ".join(inner.split())
        low = text.lower()
        if ("xlsx" in low or "/attachment/" in href) and ("katalog" in low or "baza pyta" in low):
            name = re.search(r"([\w\-ąćęłńóśźżĄĆĘŁŃÓŚŹŻ ]*\.xlsx)", text, re.I)
            return (href if href.startswith("http") else BASE + href), (name.group(1).strip() if name else text)
    return None, None


def main():
    page = get(PAGE).decode("utf-8", "replace")
    url, filename = find_xlsx_link(page)
    if not url:
        print("BŁĄD: nie znaleziono linku do bazy pytań na stronie ministerstwa", file=sys.stderr)
        sys.exit(1)

    data = get(url)
    sha = hashlib.sha256(data).hexdigest()
    old = {}
    if os.path.exists(META):
        with open(META, encoding="utf-8") as f:
            old = json.load(f)
    if old.get("sha256") == sha:
        print("Bez zmian:", filename)
        return

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp.write(data)
    questions, skipped = convert(tmp.name)
    os.unlink(tmp.name)
    if len(questions) < 500:  # zabezpieczenie przed uszkodzonym plikiem
        print(f"BŁĄD: tylko {len(questions)} pytań — nie nadpisuję bazy", file=sys.stderr)
        sys.exit(1)

    old_ids = set()
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old_ids = {q["id"] for q in json.load(f)}
    new_ids = {q["id"] for q in questions}

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(questions, f, ensure_ascii=False, separators=(",", ":"))
    meta = {
        "plik": filename,
        "zrodlo": url,
        "sha256": sha,
        "pobrano": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "liczba_pytan": len(questions),
        "nowe": sorted(new_ids - old_ids, key=lambda x: int(x) if x.isdigit() else 0) if old_ids else [],
        "usuniete": sorted(old_ids - new_ids, key=lambda x: int(x) if x.isdigit() else 0) if old_ids else [],
    }
    with open(META, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"Zaktualizowano: {filename} — {len(questions)} pytań, nowe: {len(meta['nowe'])}, usunięte: {len(meta['usuniete'])}")


if __name__ == "__main__":
    main()
