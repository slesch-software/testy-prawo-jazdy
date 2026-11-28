#!/usr/bin/env python3
"""Multimedia do pytań: pobiera paczki ZIP z gov.pl, przerabia filmy WMV na MP4
i wysyła zdjęcia + filmy do magazynu Cloudflare R2.

Uruchamiane przez GitHub Action (.github/workflows/multimedia.yml).
Wysyła TYLKO pliki, których jeszcze nie ma w magazynie — kolejne uruchomienia są szybkie.

Zmienne środowiskowe:
  R2_ACCOUNT_ID, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY  — dostęp do R2 (sekrety GitHuba)
  R2_BUCKET   — nazwa magazynu (domyślnie testy-media)
  LOCAL_ZIPS  — (do testów) ścieżki do ZIP-ów zamiast pobierania, rozdzielone ;
  DRY_RUN=1   — (do testów) nie wysyłaj, tylko przygotuj pliki w katalogu OUT
"""
import concurrent.futures as cf
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

PAGE = "https://www.gov.pl/web/infrastruktura/prawo-jazdy"
BASE = "https://www.gov.pl"
UA = {"User-Agent": "Mozilla/5.0 (aktualizator multimediow; kontakt: Slesch)"}
BUCKET = os.environ.get("R2_BUCKET", "testy-media")
DRY = os.environ.get("DRY_RUN") == "1"
REPORT = "data/media_report.json"


def log(*a):
    print(*a, flush=True)


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def find_zip_links(page_html):
    """Linki do paczek „Multimedia do pytań” (bez tłumaczeń migowych)."""
    links = []
    for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page_html, re.S | re.I):
        href = m.group(1)
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).split()).lower()
        if "multimedia" in text and "migow" not in text:
            url = href if href.startswith("http") else BASE + href
            if url not in links:
                links.append(url)
    return links


def download(url, dest):
    """Pobieranie przez curl: postęp w logu co minutę, wznawianie po zerwaniu, ponowienia."""
    import threading
    import time
    total = remote_size(url)
    log(f"Pobieram: {url}" + (f"  ({int(total) / 1e9:.2f} GB)" if total.isdigit() else ""))
    stop = threading.Event()

    def progress():
        last, t0 = 0, time.time()
        while not stop.wait(60):
            now = os.path.getsize(dest) if os.path.exists(dest) else 0
            speed = (now - last) / 60 / 1e6
            pct = f" = {now / int(total) * 100:.0f}%" if total.isdigit() and int(total) else ""
            log(f"  pobrano {now / 1e9:.2f} GB{pct}, {speed:.1f} MB/s, {int((time.time() - t0) / 60)} min")
            last = now

    th = threading.Thread(target=progress, daemon=True)
    th.start()
    try:
        for attempt in range(1, 31):
            r = subprocess.run(["curl", "-sS", "-L", "--fail", "-C", "-", "-A", UA["User-Agent"],
                                "--connect-timeout", "30", "--speed-limit", "20000", "--speed-time", "120",
                                "-o", dest, url])
            if r.returncode == 0:
                break
            log(f"  przerwa w pobieraniu (kod {r.returncode}), wznawiam — próba {attempt}")
            time.sleep(10)
        else:
            raise RuntimeError("nie udało się pobrać paczki po 30 próbach")
    finally:
        stop.set()
    log(f"  pobrano całość: {os.path.getsize(dest) / 1e9:.2f} GB")


def remote_size(url):
    try:
        req = urllib.request.Request(url, headers=UA, method="HEAD")
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.headers.get("Content-Length", "")
    except Exception:  # noqa: BLE001
        return ""


def target_key(name):
    """Nazwa pliku w magazynie: taka jak w Excelu, filmy z końcówką .mp4."""
    root, ext = os.path.splitext(name)
    return root + ".mp4" if ext.lower() in (".wmv", ".avi", ".mov", ".mpg", ".mpeg") else name


def existing_keys():
    if DRY:
        return set()
    out = subprocess.run(
        ["aws", "s3", "ls", f"s3://{BUCKET}/", "--recursive", "--endpoint-url", endpoint()],
        capture_output=True, text=True, check=True).stdout
    return {line.split(None, 3)[3] for line in out.splitlines() if len(line.split(None, 3)) == 4}


def endpoint():
    return f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"


def convert(src, dst):
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", src,
           "-map", "0:v:0", "-map", "0:a?",
           "-vf", "scale='min(1280,iw)':-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", dst]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:])


def upload(path, key):
    if DRY:
        return
    subprocess.run(["aws", "s3", "cp", path, f"s3://{BUCKET}/{key}", "--endpoint-url", endpoint(),
                    "--cache-control", "public, max-age=31536000", "--only-show-errors"], check=True)


def process_zip(zpath, wanted, done, outdir, stats):
    """wanted: {nazwa_w_excelu_małymi: nazwa_w_excelu}. Przetwarza pliki z jednej paczki."""
    with zipfile.ZipFile(zpath) as z:
        members = {os.path.basename(i.filename).lower(): i for i in z.infolist() if not i.is_dir()}
    jobs = []
    for low, excel_name in wanted.items():
        key = target_key(excel_name)
        if key in done:
            continue
        info = members.get(low)
        if info is None:  # spróbuj innego rozszerzenia (np. .jpeg zamiast .jpg)
            root = os.path.splitext(low)[0]
            info = next((m for n, m in members.items() if os.path.splitext(n)[0] == root), None)
        if info is not None:
            jobs.append((excel_name, key, info))
    log(f"  w tej paczce do zrobienia: {len(jobs)} plików")

    def work(job):
        excel_name, key, info = job
        with zipfile.ZipFile(zpath) as z:
            src = os.path.join(outdir, "src_" + re.sub(r"[^\w.-]", "_", os.path.basename(info.filename)))
            with z.open(info) as fi, open(src, "wb") as fo:
                shutil.copyfileobj(fi, fo)
        try:
            if key != excel_name:  # film do przerobienia
                dst = os.path.join(outdir, re.sub(r"[^\w.-]", "_", key))
                convert(src, dst)
                os.remove(src)
            else:
                dst = src
            upload(dst, key)
            if not DRY:
                os.remove(dst)
            return key, None
        except Exception as e:  # noqa: BLE001
            for leftover in (src,):
                if os.path.exists(leftover) and not DRY:
                    os.remove(leftover)
            return key, str(e)[-300:]

    workers = max(2, os.cpu_count() or 2)
    with cf.ThreadPoolExecutor(workers) as ex:
        for i, (key, err) in enumerate(ex.map(work, jobs), 1):
            if err:
                stats["errors"][key] = err
                log("  BŁĄD", key, err)
            else:
                done.add(key)
                stats["uploaded"] += 1
            if i % 100 == 0:
                log(f"  ... {i}/{len(jobs)}")


def main():
    with open("data/pytania.json", encoding="utf-8") as f:
        questions = json.load(f)
    names = {q["m"] for q in questions if q.get("m")}
    wanted = {n.lower(): n for n in names}
    log(f"Pliki multimediów w bazie pytań: {len(wanted)}")

    done = existing_keys()
    missing_before = [n for n in wanted.values() if target_key(n) not in done]
    log(f"Już w magazynie: {len(wanted) - len(missing_before)}, brakuje: {len(missing_before)}")
    stats = {"uploaded": 0, "errors": {}}

    prev = {}
    if os.path.exists(REPORT):
        with open(REPORT, encoding="utf-8") as f:
            prev = json.load(f)
    local = [p for p in os.environ.get("LOCAL_ZIPS", "").split(";") if p]
    links = local or (find_zip_links(get(PAGE).decode("utf-8", "replace")) if missing_before else [])
    sizes = {} if local else {u: remote_size(u) for u in links}
    if missing_before and not local and set(missing_before) <= set(prev.get("brakuje_w_paczkach", [])) \
            and sizes == prev.get("paczki", {}):
        log("Paczki na gov.pl się nie zmieniły, a brakujących plików w nich nie ma — pomijam pobieranie.")
        missing_before = []
    if missing_before:
        if not links:
            log("BŁĄD: nie znaleziono linków do paczek z multimediami")
            sys.exit(1)
        work = os.environ.get("OUT") or tempfile.mkdtemp(prefix="media_")
        os.makedirs(work, exist_ok=True)
        if sizes:  # najpierw mniejsze paczki — pierwsze pliki pojawią się szybciej
            links = sorted(links, key=lambda u: int(sizes.get(u) or 0))
        for n, link in enumerate(links, 1):
            if local:
                zpath = link
            else:
                zpath = os.path.join(work, f"paczka{n}.zip")
                download(link, zpath)
            log(f"Paczka {n}: {os.path.basename(zpath)}")
            process_zip(zpath, wanted, done, work, stats)
            if not local:
                os.remove(zpath)

    still_missing = sorted(n for n in wanted.values() if target_key(n) not in done)
    report = {
        "paczki": sizes or prev.get("paczki", {}),
        "plikow_w_bazie": len(wanted),
        "w_magazynie": len(wanted) - len(still_missing),
        "wyslano_teraz": stats["uploaded"],
        "brakuje_w_paczkach": still_missing,
        "bledy": stats["errors"],
    }
    os.makedirs("data", exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    log(f"GOTOWE: w magazynie {report['w_magazynie']}/{len(wanted)}, wysłano teraz {stats['uploaded']}, "
        f"brak w paczkach {len(still_missing)}, błędy {len(stats['errors'])}")
    if still_missing:
        log("Brakujące (pierwsze 30):", ", ".join(still_missing[:30]))


if __name__ == "__main__":
    main()
