#!/usr/bin/env python3
"""Buduje katalog znaków drogowych: data/znaki.json + rysunki w data/znaki/.

Nazwy i znaczenia: rozporządzenie w sprawie znaków i sygnałów drogowych
(tekst jednolity Dz.U. 2019 poz. 2310 + późniejsze zmiany) z api.sejm.gov.pl.
Rysunki: Wikimedia Commons (pliki „PL road sign …”); polskie znaki drogowe
nie podlegają prawu autorskiemu (art. 4 pkt 2 ustawy o prawie autorskim).

Uruchamiane przez GitHub Actions (.github/workflows/znaki.yml).
Użycie: python3 scripts/znaki.py [--bez-rysunkow] [--tekst plik.txt ...]
"""
import html, json, os, re, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(ROOT, "data", "znaki.json")
IMG_DIR = os.path.join(ROOT, "data", "znaki")
UA = "testy-na-prawko/1.0 (https://github.com/slesch-software/testy-prawo-jazdy; slesch.software@gmail.com)"

# tekst jednolity, potem zmiany — w kolejności chronologicznej
ACTS = ["DU/2019/2310", "DU/2021/433", "DU/2021/2065", "DU/2022/2372", "DU/2026/133"]

GROUPS = [
    ("A", "Znaki ostrzegawcze (A)"), ("B", "Znaki zakazu (B)"), ("C", "Znaki nakazu (C)"),
    ("D", "Znaki informacyjne (D)"), ("E", "Znaki kierunku i miejscowości (E)"),
    ("F", "Znaki uzupełniające (F)"), ("T", "Tabliczki (T)"),
    ("G", "Dodatkowe znaki przed przejazdami kolejowymi (G)"),
    ("AT/BT", "Dodatkowe znaki dla kierujących tramwajami (AT, BT)"),
    ("R", "Dodatkowe znaki szlaków rowerowych (R)"),
    ("W", "Dodatkowe znaki dla kierujących pojazdami wojskowymi (W)"),
    ("P", "Znaki poziome (P)"), ("S", "Sygnały świetlne dla kierujących i pieszych (S)"),
    ("SB/ST", "Sygnały świetlne dla pojazdów na regularnych liniach (SB, ST)"),
    ("U", "Urządzenia bezpieczeństwa ruchu drogowego (U)"),
]

CODE = r"(AT|BT|SB|ST|[ABCDEFGTPSURW])\s?[-–‑]\s?([0-9lIO]{1,2})([a-z]{0,2})"
RX_DEF = re.compile(r"(?<![A-Za-z])" + CODE + r"\s*[„\"]([^”\"„]{2,160})[”\"]")


def group_of(prefix):
    return "AT/BT" if prefix in ("AT", "BT") else "SB/ST" if prefix in ("SB", "ST") else prefix


def norm_code(p, num, suf):
    num = num.replace("l", "1").replace("I", "1").replace("O", "0")
    return f"{p}-{int(num)}{suf}"


def fetch(url, binary=False, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            return data if binary else data.decode("utf-8", "replace")
        except Exception as e:
            if i == tries - 1:
                raise
            print(f"  ponawiam ({e})", flush=True)
            time.sleep(3 * (i + 1))


class Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}

    def __init__(self):
        super().__init__(); self.out = []; self.skip = 0

    def handle_starttag(self, tag, a):
        if tag in ("script", "style"): self.skip += 1
        if tag in self.BLOCK: self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"): self.skip -= 1
        if tag in self.BLOCK: self.out.append("\n")

    def handle_data(self, d):
        if not self.skip: self.out.append(d)


def html_to_text(h):
    t = Text(); t.feed(h); return html.unescape("".join(t.out))


def act_text(eli):
    """Tekst aktu: HTML z API Sejmu, a gdy go nie ma — PDF przez pdftotext."""
    base = f"https://api.sejm.gov.pl/eli/acts/{eli}"
    meta = json.loads(fetch(base))
    if meta.get("textHTML"):
        return html_to_text(fetch(base + "/text.html"))
    pdf = fetch(base + "/text.pdf", binary=True)
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf); name = f.name
    try:
        return subprocess.run(["pdftotext", "-layout", name, "-"], capture_output=True, text=True, check=True).stdout
    finally:
        os.unlink(name)


UNIT = re.compile(r"^\s*(?:„?§\s*\d+[a-z]*\.|\d+[a-z]*\.)\s", re.M)
# w aktach zmieniających kolejne zmiany to punkty „1) w § 5 …”, „2) po § 58 dodaje się …”
UNIT_ZM = re.compile(r"^\s*(?:„?§\s*\d+[a-z]*\.|\d+[a-z]*\.|\d+[a-z]*\)\s+(?:w|we|po|§|uchyla|dodaje|załącznik)\b)\s?", re.M)


def units(text, amend=False):
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"-\n(?=[a-ząćęłńóśźż])", "", text)  # łamanie wyrazów w PDF
    starts = [m.start() for m in (UNIT_ZM if amend else UNIT).finditer(text)] or [0]
    if starts[0] != 0: starts.insert(0, 0)
    starts.append(len(text))
    for a, b in zip(starts, starts[1:]):
        u = re.sub(r"\s+", " ", text[a:b]).strip()
        if u: yield u


def clean_meaning(u):
    u = re.sub(r"^„?§\s*\d+[a-z]*\.\s*", "", u)
    u = re.sub(r"^\d+[a-z]*\.\s*", "", u).strip(" „”")
    if len(u) > 900:
        cut = u.rfind(". ", 0, 900)
        u = u[: cut + 1 if cut > 300 else 900] + " …"
    return u


def is_definition(u, start):
    before = u[max(0, start - 30):start]
    return bool(re.search(r"(Znak|Znaki|Sygna\w*|Tabliczk\w*|Urządzeni\w*|\d+\)|:)\s*[„\"]?\s*$", before)) or start < 12


def parse(texts):
    """texts: lista tekstów aktów w kolejności chronologicznej."""
    signs = {}
    for idx, text in enumerate(texts):
        for u in units(text, amend=idx > 0):
            ms = list(RX_DEF.finditer(u))
            # lista „Znaki: 1) A-1 „…”, 2) A-2 „…” – ostrzegają o …” → znaczenie = wspólne zakończenie
            tail = ""
            if len(ms) >= 2 and re.search(r"\b1\)", u):
                tail = re.sub(r"^[\s,;:–—\-]+", "", u[ms[-1].end():]).strip()
                tail = tail[0].upper() + tail[1:] if len(tail) > 15 else ""
                # znaczenie pokazujemy przy jednym znaku: „Ostrzegają o…” → „Ostrzega o…”
                tail = re.sub(r"^(\w+?)(ają|ują)\b", lambda w: w.group(1) + ("a" if w.group(2) == "ają" else "uje"), tail)
            for m in ms:
                code = norm_code(*m.group(1, 2, 3))
                name = re.sub(r"\s+", " ", m.group(4)).strip()
                d = is_definition(u, m.start())
                cur = signs.get(code)
                if cur is None or (d and (not cur["_def"] or idx > cur["_act"])):
                    signs[code] = {"k": code, "g": group_of(m.group(1)), "n": name, "z": clean_meaning(tail or u), "_def": d, "_act": idx}
    return signs


def sort_key(code):
    p, rest = code.split("-", 1)
    m = re.match(r"(\d+)(.*)", rest)
    order = [g for g, _ in GROUPS]
    return (order.index(group_of(p)) if group_of(p) in order else 99, p, int(m.group(1)), m.group(2))


# ---------- rysunki z Wikimedia Commons ----------
API = "https://commons.wikimedia.org/w/api.php"


def api(params):
    params = dict(params, format="json", formatversion="2")
    return json.loads(fetch(API + "?" + urllib.parse.urlencode(params)))


def strip_tags(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(s or ""))).strip()


def imageinfo(titles):
    res = {}
    for i in range(0, len(titles), 40):
        part = titles[i:i + 40]
        r = api({"action": "query", "titles": "|".join(part), "redirects": 1, "prop": "imageinfo",
                 "iiprop": "url|extmetadata", "iiurlwidth": 240})
        q = r.get("query", {})
        back = {}
        for n in q.get("normalized", []): back[n["to"]] = n["from"]
        for n in q.get("redirects", []): back[n["to"]] = back.get(n["from"], n["from"])
        for pg in q.get("pages", []):
            ii = (pg.get("imageinfo") or [None])[0]
            if not ii or pg.get("missing"): continue
            em = ii.get("extmetadata", {})
            res[back.get(pg["title"], pg["title"])] = {
                "plik": pg["title"], "thumb": ii.get("thumburl") or ii.get("url"),
                "lic": strip_tags(em.get("LicenseShortName", {}).get("value")),
                "autor": strip_tags(em.get("Artist", {}).get("value"))[:120]}
        time.sleep(0.5)
    return res


def find_by_prefix(code):
    for prefix in (f"PL road sign {code}", f"PL urządzenie {code}", f"PL sygnał {code}"):
        r = api({"action": "query", "list": "allimages", "aiprefix": prefix, "ailimit": 20})
        for im in r.get("query", {}).get("allimages", []):
            rest = im["name"].replace("_", " ")[len(prefix):]
            if rest[:1] in (".", "-", " ", "_"):
                return "File:" + im["name"]
        time.sleep(0.3)
    return None


def pictures(signs, report):
    os.makedirs(IMG_DIR, exist_ok=True)
    cand = {}
    for code in signs:
        cand[code] = [f"File:PL road sign {code}.svg", f"File:PL urządzenie {code}.svg", f"File:Znak {code}.svg"]
    titles = sorted({t for v in cand.values() for t in v})
    info = imageinfo(titles)
    missing = []
    for code, s in signs.items():
        hit = next((info[t] for t in cand[code] if t in info), None)
        if not hit:
            t = find_by_prefix(code)
            if t:
                hit = imageinfo([t]).get(t)
        if not hit:
            missing.append(code); continue
        fn = re.sub(r"[^A-Za-z0-9_-]", "_", code) + ".png"
        path = os.path.join(IMG_DIR, fn)
        old = s.get("_old_plik")
        if not os.path.exists(path) or old != hit["plik"]:
            try:
                with open(path, "wb") as f: f.write(fetch(hit["thumb"], binary=True))
                report["pobrane"] += 1
                time.sleep(0.2)
            except Exception as e:
                report["bledy"].append(f"{code}: {e}"); continue
        s.update({"img": "data/znaki/" + fn, "plik": hit["plik"], "lic": hit["lic"], "autor": hit["autor"]})
    report["bez_rysunku"] = missing


def main():
    args = sys.argv[1:]
    texts = []
    if "--tekst" in args:
        for f in args[args.index("--tekst") + 1:]:
            if f.startswith("--"): break
            texts.append(open(f, encoding="utf-8").read())
    else:
        for eli in ACTS:
            print("Pobieram", eli, flush=True)
            try: texts.append(act_text(eli))
            except Exception as e: print("  nie udało się:", e, flush=True)
    if not texts:
        sys.exit("Brak tekstu rozporządzenia")
    signs = parse(texts)
    if len(signs) < 150:
        sys.exit(f"Za mało znaków ({len(signs)}) — coś nie tak z tekstem rozporządzenia, nie nadpisuję danych")
    old = {}
    if os.path.exists(OUT_JSON):
        try: old = {s["k"]: s for s in json.load(open(OUT_JSON, encoding="utf-8"))["znaki"]}
        except Exception: pass
    for k, s in signs.items():
        if k in old and old[k].get("plik"): s["_old_plik"] = old[k]["plik"]
    report = {"pobrane": 0, "bledy": [], "bez_rysunku": []}
    if "--bez-rysunkow" not in args:
        pictures(signs, report)
    out = []
    for k in sorted(signs, key=sort_key):
        s = {x: y for x, y in signs[k].items() if not x.startswith("_")}
        out.append(s)
    counts = {}
    for s in out: counts[s["g"]] = counts.get(s["g"], 0) + 1
    data = {"grupy": [{"g": g, "n": n} for g, n in GROUPS if counts.get(g)],
            "zrodlo": "Rozporządzenie Ministrów Infrastruktury oraz Spraw Wewnętrznych i Administracji w sprawie znaków i sygnałów drogowych (Dz.U. 2019 poz. 2310 z późn. zm.)",
            "akty": ACTS, "pobrano": time.strftime("%Y-%m-%d"), "znaki": out}
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(ROOT, "data", "znaki_raport.json"), "w", encoding="utf-8") as f:
        json.dump({"znakow": len(out), "w_grupach": counts, **report}, f, ensure_ascii=False, indent=1)
    print(f"Zapisano {len(out)} znaków; grupy: {counts}")
    print(f"Rysunki: pobrano {report['pobrane']}, bez rysunku {len(report['bez_rysunku'])}: {' '.join(report['bez_rysunku'][:80])}")
    if report["bledy"]: print("Błędy:", report["bledy"][:20])


if __name__ == "__main__":
    main()
