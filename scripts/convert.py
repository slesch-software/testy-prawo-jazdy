#!/usr/bin/env python3
"""Zamienia oficjalny katalog pytań (xlsx z gov.pl) na data/pytania.json.

Użycie: python scripts/convert.py sciezka/do/KATALOG.xlsx [data/pytania.json]
"""
import json
import os
import re
import sys

import openpyxl


# Działy tematyczne — przypisywane automatycznie po słowach w treści pytania i odpowiedzi.
# Kolejność ma znaczenie: pytanie trafia do pierwszego pasującego działu. Ostatni dział = reszta.
TOPICS = [
    ("Pierwszeństwo", r"pierwsze[nń]st|ustąpi|ustępowa"),
    ("Przejazdy kolejowe i tramwaje", r"przejazd\w* kolej|tramwaj|torowisk|pojazd\w* szynow"),
    ("Piesi, rowerzyści, hulajnogi", r"piesz|przejści\w* dla|rower|hulajn|urządzen\w* transportu osobist"),
    ("Wyprzedzanie, omijanie, wymijanie", r"wyprzedz|omija|wymija"),
    ("Prędkość i odstępy", r"prędko|km/h|hamowa|odstęp"),
    ("Zatrzymanie, postój, parkowanie", r"zatrzyma|postój|postoju|parkow|parking"),
    ("Światła i sygnały ostrzegawcze", r"świat|sygnał|sygnaliz|kierunkowskaz|klakson"),
    ("Skręcanie, zawracanie, pasy ruchu", r"skręc|zawraca|pas\w* ruchu|zmian\w* pas|cofa"),
    ("Autostrady i drogi ekspresowe", r"autostrad|ekspresow"),
    ("Pierwsza pomoc i wypadki", r"poszkodowan|pierwszej pomocy|resuscyt|krwotok|wypadk|kolizj|złamani|oparzen"),
    ("Alkohol, zdrowie, zmęczenie", r"alkohol|narkot|leki|zmęcz|senno|promil"),
    ("Pojazd, przewóz osób i ładunku", r"opon|hamulc|olej|akumulator|silnik|ładun|przyczep|holowa|fotelik|pas\w* bezpiecz|dzieck|bagaż|lusterk|ABS|ESP|gaśnic"),
    ("Dokumenty i obowiązki kierowcy", r"prawo jazdy|dokument|mandat|punkt\w* karn|ubezpiecz|rejestrac|badani\w* technicz"),
    ("Znaki i oznakowanie", r"znak|tabliczk|oznakowan|lini[aię]|strzałk"),
    ("Inne sytuacje drogowe", r""),
]
_TOPIC_RE = [re.compile(p, re.I) for _, p in TOPICS[:-1]]


def topic_of(text):
    for i, rx in enumerate(_TOPIC_RE):
        if rx.search(text):
            return i
    return len(TOPICS) - 1


def txt(v):
    if v is None:
        return ""
    return str(v).strip()


def scope_of(v):
    s = txt(v).lower()
    if s.startswith("pod"):
        return "P"  # podstawowy
    if s.startswith("spec") or s.startswith("spe"):
        return "S"  # specjalistyczny
    return ""


def media_type(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in ("jpg", "jpeg", "png", "gif", "webp"):
        return "img"
    if ext in ("wmv", "mp4", "webm", "avi", "mov"):
        return "video"
    return ""


def convert(xlsx_path):
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    ws = wb["katalog"] if "katalog" in wb.sheetnames else wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = [txt(h) for h in next(rows)]

    def col(name):
        return header.index(name)

    i_num, i_q = col("Numer pytania"), col("Pytanie")
    i_a, i_b, i_c = col("Odpowiedź A"), col("Odpowiedź B"), col("Odpowiedź C")
    i_ok, i_media = col("Poprawna odp"), col("Media")
    i_scope, i_pts, i_cat = col("Zakres struktury"), col("Liczba punktów"), col("Kategorie")

    out, skipped = [], 0
    for r in rows:
        num, q = txt(r[i_num]), txt(r[i_q])
        ok = txt(r[i_ok]).upper()
        scope = scope_of(r[i_scope])
        if not num or not q or ok not in ("T", "N", "A", "B", "C") or not scope:
            skipped += 1
            continue
        try:
            pts = int(float(txt(r[i_pts])))
        except ValueError:
            skipped += 1
            continue
        media = txt(r[i_media])
        item = {
            "id": num,
            "q": q,
            "s": scope,
            "p": pts,
            "ok": ok,
            "cat": [c.strip() for c in txt(r[i_cat]).split(",") if c.strip()],
        }
        if scope == "S":
            item["ans"] = [txt(r[i_a]), txt(r[i_b]), txt(r[i_c])]
        item["t"] = topic_of(q + " " + " ".join(item.get("ans", [])))
        if media:
            item["m"] = media
            item["mt"] = media_type(media)
        out.append(item)
    return out, skipped


def main():
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else "data/pytania.json"
    questions, skipped = convert(src)
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(questions, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Zapisano {len(questions)} pytań do {dst} (pominięto {skipped} pustych/błędnych wierszy)")


if __name__ == "__main__":
    main()
