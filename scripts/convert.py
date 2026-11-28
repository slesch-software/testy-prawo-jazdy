#!/usr/bin/env python3
"""Zamienia oficjalny katalog pytań (xlsx z gov.pl) na data/pytania.json.

Użycie: python scripts/convert.py sciezka/do/KATALOG.xlsx [data/pytania.json]
"""
import json
import os
import sys

import openpyxl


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
