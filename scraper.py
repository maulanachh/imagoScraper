#!/usr/bin/env python3
import csv, json, time, os, datetime
from urllib.parse import urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

# KONFIGURASI
BASE_URL = "https://www.detik.com"
SEARCH_URL = f"{BASE_URL}/search/searchall"
HEADERS = { 
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124 Safari/537.36",
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)
MAX_SEARCH_PAGES = 3              
DELAY_BETWEEN_REQUESTS = 0.6     

# FUNGSI PEMBANTU 
def clean_text(s):
    """Membersihkan spasi berlebih dan newline dari teks"""
    if not s:
        return None
    return " ".join(s.split()).strip()

def is_junk_text(t):
    """Filter teks yang terindikasi sampah/iklan dari artikel"""
    if not t:
        return False
    tl = t.lower()
    junk = [
        "baca juga","iklan","advertisement","ads","scroll to continue",
        "lihat juga","read more","follow us","share this","simak juga video",
        "subscribe","berlangganan","klik di sini","click here","tonton video", "lihat video", "tonton juga video", "simak video"
    ]
    if len(t.strip()) < 20 and t.strip().isupper():
        return True
    return any(k in tl for k in junk)

def get_soup(url):
    """fungsi parsing html"""
    r = SESSION.get(url, timeout=15, allow_redirects=True)
    r.raise_for_status()  # handling error jika respon HTTP (404/500) langsung raise
    return BeautifulSoup(r.text, "html.parser")

# EKSTRAKSI BERITA
def extract_from_soup(soup):
    """Mengambil Title, Waktu, Gambar, dan Isi berita dari halaman detail"""
    # Judul
    h1 = soup.select_one("h1.detail__title") or soup.find("h1")
    title = clean_text(h1.get_text()) if h1 else None

    # Waktu publikasi
    time_el = soup.select_one("div.detail__date") or soup.select_one("time")
    pub_time = clean_text(time_el.get_text()) if time_el else None

    # Gambar (meta og:image atau img di body)
    og = soup.select_one('meta[property="og:image"]')
    image = og["content"] if og and og.get("content") else None
    if not image:
        img_tag = soup.select_one("div.detail__media img, article img")
        if img_tag:
            image = img_tag.get("src") or img_tag.get("data-src")

    # Isi berita (filter dari <p>)
    paras = []
    body_container = soup.select_one("div.detail__body-text") or soup.select_one("article")
    if body_container:
        for p in body_container.find_all("p"):
            txt = clean_text(p.get_text())
            if not txt: continue
            if is_junk_text(txt): continue  # abaikan iklan
            if len(txt) < 30: continue      # abaikan jika kalimat terlalu pendek
            paras.append(txt)

    return title, pub_time, image, paras

def fetch_full_article(url):
    """ambil artikel lengkap, dan cek apakah ada pagination pada artikel detailnya, jika iya ambil dari semua page"""
    try:
        first_soup = get_soup(url)
        title, pub_time, image, paras = extract_from_soup(first_soup)

        body_text = "\n\n".join(paras) if paras else None
        return {
            "title": title,
            "publication_time": pub_time,
            "image_link": image,
            "body_text": body_text
        }
    except Exception:
        # handle error jika gagal parsing, set value ke none semua
        return {"title": None, "publication_time": None, "image_link": None, "body_text": None}

# CRAWLER PENCARIAN 
def scrape_search(query, siteid="3", max_pages=MAX_SEARCH_PAGES):
    """scrape hasil pencarian di Detik dengan parameter/keyword"""
    collected = []
    seen = set()

    for p in range(1, max_pages + 1):
        print(f"Fetching search page {p} untuk '{query}' ...")
        params = {"query": query, "page": p, "sortby": "time", "siteid": siteid}
        try:
            r = SESSION.get(SEARCH_URL, params=params, timeout=15)
            r.raise_for_status()
            soup = BeautifulSoup(r.text, "html.parser")

            # sampling link artikel di halaman pencarian
            candidates = []
            for sel in ["div.media__list article", "article.media", "article"]:
                for art in soup.select(sel):
                    a = art.find("a", href=True)
                    if a: candidates.append(a["href"])

            # kondisi ketika tidak ditemukan, coba search dengan selector lain
            if not candidates:
                for a in soup.select("h2 a, h3 a"):
                    if a.get("href"): candidates.append(a["href"])

            for href in candidates:
                if not href.startswith("http"):
                    href = urljoin(BASE_URL, href)
                if href in seen:
                    continue
                seen.add(href)

                print("  -> Scraping artikel:", href)
                data = fetch_full_article(href)

                if data.get("title") or data.get("body_text"):
                    item = {
                        "title": data.get("title"),
                        "image_link": data.get("image_link"),
                        "body_text": data.get("body_text"),
                        "publication_time": data.get("publication_time"),
                        "link": href,
                    }
                    collected.append(item)
                    print("     Judul:", (data.get("title") or "")[:60])
                time.sleep(DELAY_BETWEEN_REQUESTS)

        except requests.RequestException as e:
            print("  [Error jaringan]:", e)
        except Exception as e:
            print("  [Error parsing]:", e)

    return collected

# SAVE
def save_json(data, folder, fname_base):
    """Simpan hasil scraping ke JSON dengan timestamp"""
    os.makedirs(folder, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = os.path.join(folder, f"{fname_base}_{ts}.json")
    with open(fname, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("Saved JSON:", fname)

def save_csv(data, folder, fname_base):
    """Simpan hasil scraping ke CSV dengan timestamp"""
    os.makedirs(folder, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = os.path.join(folder, f"{fname_base}_{ts}.csv")
    keys = ["title", "image_link", "body_text", "publication_time", "link"]
    with open(fname, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        for row in data:
            writer.writerow({k: (row.get(k) or "") for k in keys})
    print("Saved CSV:", fname)

# MAIN PROGRAM
if __name__ == "__main__":
    kw = input("Masukkan kata kunci pencarian : ").strip()
    if not kw:
        print("Kata kunci kosong, keluar.")
        raise SystemExit(1)

    out = scrape_search(kw, siteid="3", max_pages=MAX_SEARCH_PAGES)

    print(f"\nTotal berita terkumpul: {len(out)}")
    for i, it in enumerate(out, 1):
        preview = (it.get("body_text") or "")[:200].replace("\n", " ")
        print(f"{i}. {it.get('title') or '-'} ({it.get('publication_time')})")
        print("    ", it.get("link"))
        print("    preview:", preview + ("..." if len(preview) >= 200 else ""))
        print("-" * 80)

    fname_base = f"detik_{kw.replace(' ', '_')}"
    folder = fname_base
    save_json(out, folder, fname_base)
    save_csv(out, folder, fname_base)
