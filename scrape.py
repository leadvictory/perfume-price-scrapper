import os
import pandas as pd
import cloudscraper
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from urllib.parse import urlparse

# ---------------- HELPERS ----------------

def strip_last_slug(url):
    if "-" not in url:
        return url
    return url.rsplit("-", 1)[0]


def insert_before_last_slug(url, suffix):
    if "-" not in url:
        return url + suffix
    base, last = url.rsplit("-", 1)
    return f"{base}{suffix}-{last}"


def normalize_price(price):
    if not price:
        return None
    return (
        price.replace("TL", "")
        .replace(".", "")
        .replace(",", ".")
        .strip()
    )

def parent_sku_from_url(url):
    return urlparse(url).path.rstrip("/").split("/")[-1].upper()

def variant_sku(parent_sku, size):
    return f"{parent_sku}-{size.upper()}"

def make_scraper():
    return cloudscraper.create_scraper(
        browser={"browser": "chrome", "platform": "windows", "desktop": True}
    )

from requests.exceptions import ReadTimeout, ConnectionError

def fetch_price(scraper, url, retries=3):
    for attempt in range(retries):
        try:
            r = scraper.get(url, timeout=10)
            if r.status_code != 200:
                return None

            soup = BeautifulSoup(r.text, "html.parser")
            tag = soup.select_one("div.product-price-old")
            return normalize_price(tag.get_text(strip=True)) if tag else None

        except (ReadTimeout, ConnectionError):
            if attempt == retries - 1:
                return None

# ---------------- CONFIG ----------------

BASE_URL = "https://www.dekantparfum.com.tr"
CATEGORY_URL = "https://www.dekantparfum.com.tr/kategori/niche-parfum?marka=lancome,memo,narciso-rodriguez,parfums-de-marly,yves-saint-laurent"

VARIANTS = {
    "5ml": "-5-ml",
    "10ml": "-10-ml",
    "15ml": "-15-ml",
    "30ml": "-30-ml",
}

scraper = cloudscraper.create_scraper(
    browser={"browser": "chrome", "platform": "windows", "desktop": True}
)

# ---------------- ALL WOOCOMMERCE FIELDS ----------------

FIELDS = [
    "Kimlik","Tür","Stok kodu (SKU)","GTIN, UPC, EAN veya ISBN","İsim",
    "Yayımlanmış","Öne çıkan?","Katalogda görünürlük","Kısa açıklama",
    "Açıklama","İndirimli fiyatın başladığı tarih","İndirimli fiyatın bittiği tarih",
    "Vergi durumu","Vergi sınıfı","Stokta?","Stok","Düşük stok miktarı",
    "Ön Siparişe İzin Ver?","Ayrı ayrı mı satılıyor?","Ağırlık (kg)",
    "Uzunluk (cm)","Genişlik (cm)","Yükseklik (cm)",
    "Müşteri değerlendirmelerine izin verilsin mi?","Satın alma notu",
    "İndirimli satış fiyatı","Normal fiyat","Kategoriler","Etiketler",
    "Gönderim sınıfı","Görseller","İndirme sınırı","İndirme sona erme günü",
    "Ebeveyn","Gruplanmış ürünler","Yukarı satışlar","Çapraz satışlar",
    "Harici URL","Düğme metni","Konum","Swatches Attributes",
    "Markalar","Marka","Nitelik 1 ismi","Nitelik 1 değer(ler)i",
    "Nitelik 1 görünür","Nitelik 1 genel"
]


def empty_row():
    return {field: "" for field in FIELDS}


# ---------------- COLLECT PRODUCTS ----------------
product_urls = set()
tp = 1

while True:
    paged_url = f"{CATEGORY_URL}&tp={tp}"
    print(f"Fetching page tp={tp}")

    resp = scraper.get(paged_url, timeout=20)
    if resp.status_code != 200:
        print("❌ Page failed, stopping")
        break

    soup = BeautifulSoup(resp.text, "html.parser")

    page_urls = {
        urljoin(BASE_URL, a["href"])
        for a in soup.select('a[href^="/urun/"]')
    }

    # Stop condition: no new products
    new_urls = page_urls - product_urls
    if not new_urls:
        print("✅ No new products found — stopping pagination")
        break

    product_urls.update(new_urls)
    print(f"➕ Added {len(new_urls)} new products (total {len(product_urls)})")

    tp += 1

print(f"Found {len(product_urls)} products")

rows = []

# ---------------- SCRAPE ----------------

def scrape_product(base_url):
    scraper = make_scraper()
    rows = []

    print(f"Scraping: {base_url}")

    base_resp = scraper.get(base_url, timeout=40)
    if base_resp.status_code != 200:
        return rows

    soup = BeautifulSoup(base_resp.text, "html.parser")

    name_tag = soup.select_one("div.product-title h1")
    if not name_tag:
        return rows

    name = name_tag.get_text(strip=True)

    brand_tag = soup.select_one("div.product-brand a[title]")
    brand = brand_tag["title"].strip() if brand_tag else ""

    img_tag = soup.select_one('#product-thumb-image a[data-image]')
    img_url = ""
    if img_tag:
        img_url = img_tag["data-image"]
        if img_url.startswith("//"):
            img_url = "https:" + img_url

    parent_sku = parent_sku_from_url(base_url)

    # ---------------- PARENT PRODUCT ----------------

    parent = empty_row()
    parent.update({
        "Tür": "variable",
        "Stok kodu (SKU)": parent_sku,
        "İsim": name,
        "Yayımlanmış": 1,
        "Öne çıkan?": 0,
        "Katalogda görünürlük": "visible",
        "Vergi durumu": "taxable",
        "Stokta?": 1,
        "Ön Siparişe İzin Ver?": 0,
        "Ayrı ayrı mı satılıyor?": 0,
        "Müşteri değerlendirmelerine izin verilsin mi?": 1,
        "Görseller": img_url,
        "Marka": brand,
        "Nitelik 1 ismi": "Size",
        "Nitelik 1 değer(ler)i": "5ml | 10ml | 15ml | 30ml",
        "Nitelik 1 görünür": 1,
        "Nitelik 1 genel": 0,
    })

    rows.append(parent)

    # ---------------- VARIANTS ----------------

    for size, suffix in VARIANTS.items():
        price = (
            fetch_price(scraper, base_url + suffix)
            or fetch_price(scraper, strip_last_slug(base_url) + suffix)
            or fetch_price(scraper, insert_before_last_slug(base_url, suffix))
        )

        if not price:
            continue

        variant = empty_row()
        variant.update({
            "Tür": "variation",
            "Stok kodu (SKU)": variant_sku(parent_sku, size),
            "İsim": f"{name} - {size}",
            "Yayımlanmış": 1,
            "Öne çıkan?": 0,
            "Katalogda görünürlük": "visible",
            "Konum": "child",    
            "Ebeveyn": parent_sku,
            "Normal fiyat": price,
            "Stokta?": 1,
            "Ön Siparişe İzin Ver?": 0,
            "Ayrı ayrı mı satılıyor?": 0,
            "Müşteri değerlendirmelerine izin verilsin mi?": 0,
            "Nitelik 1 ismi": "Size",
            "Nitelik 1 değer(ler)i": size,
            "Nitelik 1 genel": 0,
        })

        rows.append(variant)

    print(f"✔ Done: {name}")
    return rows

# ---------------- SAVE ----------------
from concurrent.futures import ThreadPoolExecutor, as_completed

rows = []

MAX_WORKERS = 6  # safe for Cloudflare

with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
    futures = {
        executor.submit(scrape_product, url): url
        for url in product_urls
    }

    for future in as_completed(futures):
        result = future.result()
        if result:
            rows.extend(result)

df = pd.DataFrame(rows, columns=FIELDS)
df.to_csv("woocommerce_import_2.csv", index=False, encoding="utf-8-sig")

print("✅ Saved woocommerce_import.csv")