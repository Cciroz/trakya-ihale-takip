import json
import re
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://ilan.gib.gov.tr/"
PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

HTML_DOSYASI = CIKTI_KLASORU / "gib_ana_sayfa.html"
JSON_DOSYASI = CIKTI_KLASORU / "gib_yapi_testi.json"


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin).replace("\xa0", " ").split()
    ).strip()


def sayfayi_indir():
    oturum = requests.Session()

    oturum.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/130.0 Safari/537.36"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,"
                "application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Language": "tr-TR,tr;q=0.9",
        }
    )

    print("GİB Hacizli Mal İlanları indiriliyor...")
    print(f"Adres: {BASE_URL}")

    try:
        cevap = oturum.get(
            BASE_URL,
            timeout=30,
            allow_redirects=True,
        )
    except requests.RequestException as hata:
        print(f"BAĞLANTI HATASI: {hata}")
        return None

    print(f"HTTP durum kodu: {cevap.status_code}")
    print(f"Son adres: {cevap.url}")
    print(f"İndirilen veri: {len(cevap.content):,} bayt")

    if cevap.status_code != 200:
        return None

    if not cevap.encoding:
        cevap.encoding = "utf-8"

    return cevap.text


def selectleri_oku(soup):
    sonuclar = []

    for sira, select in enumerate(
        soup.find_all("select"),
        start=1,
    ):
        secenekler = []

        for option in select.find_all("option"):
            secenekler.append(
                {
                    "metin": temizle(
                        option.get_text(" ", strip=True)
                    ),
                    "value": temizle(option.get("value")),
                }
            )

        sonuclar.append(
            {
                "sira": sira,
                "name": temizle(select.get("name")),
                "id": temizle(select.get("id")),
                "class": " ".join(select.get("class", [])),
                "secenekler": secenekler,
            }
        )

    return sonuclar


def inputlari_oku(soup):
    sonuclar = []

    for sira, alan in enumerate(
        soup.find_all("input"),
        start=1,
    ):
        sonuclar.append(
            {
                "sira": sira,
                "name": temizle(alan.get("name")),
                "id": temizle(alan.get("id")),
                "type": temizle(alan.get("type")),
                "value": temizle(alan.get("value")),
                "placeholder": temizle(
                    alan.get("placeholder")
                ),
                "class": " ".join(alan.get("class", [])),
            }
        )

    return sonuclar


def formlari_oku(soup):
    sonuclar = []

    for sira, form in enumerate(
        soup.find_all("form"),
        start=1,
    ):
        sonuclar.append(
            {
                "sira": sira,
                "method": temizle(
                    form.get("method", "GET")
                ).upper(),
                "action": urljoin(
                    BASE_URL,
                    temizle(form.get("action")),
                ),
                "id": temizle(form.get("id")),
                "class": " ".join(form.get("class", [])),
            }
        )

    return sonuclar


def baglantilari_oku(soup):
    sonuclar = []

    for baglanti in soup.find_all("a", href=True):
        metin = temizle(
            baglanti.get_text(" ", strip=True)
        )
        href = temizle(baglanti.get("href"))

        birlesik = f"{metin} {href}".casefold()

        if not any(
            ifade in birlesik
            for ifade in [
                "ilan",
                "detay",
                "araç",
                "arac",
                "konut",
                "arsa",
                "menkul",
                "page",
                "sayfa",
            ]
        ):
            continue

        sonuclar.append(
            {
                "metin": metin,
                "href": href,
                "tam_adres": urljoin(BASE_URL, href),
                "class": " ".join(
                    baglanti.get("class", [])
                ),
                "onclick": temizle(
                    baglanti.get("onclick")
                ),
            }
        )

    return sonuclar


def script_adreslerini_bul(soup):
    adresler = []

    for script in soup.find_all("script", src=True):
        adresler.append(
            urljoin(
                BASE_URL,
                temizle(script.get("src")),
            )
        )

    return adresler


def api_adaylarini_bul(html):
    desenler = [
        r"""["']([^"']*(?:api|Api)[^"']*)["']""",
        r"""["']([^"']*(?:ilan|Ilan)[^"']*(?:liste|Liste|detay|Detay)[^"']*)["']""",
        r"""(?:url|URL)\s*:\s*["']([^"']+)["']""",
        r"""fetch\(\s*["']([^"']+)["']""",
    ]

    bulunanlar = set()

    for desen in desenler:
        for eslesme in re.findall(
            desen,
            html,
            flags=re.IGNORECASE,
        ):
            deger = temizle(eslesme)

            if deger and len(deger) <= 500:
                bulunanlar.add(deger)

    return sorted(bulunanlar)


def main():
    print("=" * 72)
    print("GİB BAĞLANTI VE YAPI TESTİ")
    print("=" * 72)
    print("Veritabanında değişiklik yapılmaz.")

    html = sayfayi_indir()

    if html is None:
        raise SystemExit(1)

    CIKTI_KLASORU.mkdir(exist_ok=True)

    HTML_DOSYASI.write_text(
        html,
        encoding="utf-8",
    )

    soup = BeautifulSoup(html, "lxml")

    baslik = (
        temizle(
            soup.title.get_text(" ", strip=True)
        )
        if soup.title
        else ""
    )

    selectler = selectleri_oku(soup)
    inputlar = inputlari_oku(soup)
    formlar = formlari_oku(soup)
    baglantilar = baglantilari_oku(soup)
    scriptler = script_adreslerini_bul(soup)
    api_adaylari = api_adaylarini_bul(html)

    sonuc = {
        "sayfa_basligi": baslik,
        "html_bayt": len(html.encode("utf-8")),
        "select_sayisi": len(selectler),
        "input_sayisi": len(inputlar),
        "form_sayisi": len(formlar),
        "baglanti_sayisi": len(baglantilar),
        "script_sayisi": len(scriptler),
        "api_adayi_sayisi": len(api_adaylari),
        "selectler": selectler,
        "inputlar": inputlar,
        "formlar": formlar,
        "baglantilar": baglantilar[:100],
        "scriptler": scriptler,
        "api_adaylari": api_adaylari[:100],
    }

    JSON_DOSYASI.write_text(
        json.dumps(
            sonuc,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print(f"Sayfa başlığı: {baslik}")
    print(f"Select sayısı: {len(selectler)}")
    print(f"Input sayısı: {len(inputlar)}")
    print(f"Form sayısı: {len(formlar)}")
    print(f"İlgili bağlantı: {len(baglantilar)}")
    print(f"Script sayısı: {len(scriptler)}")
    print(f"API adayı: {len(api_adaylari)}")

    print()
    print("SELECT ALANLARI")
    print("-" * 72)

    for select in selectler:
        print()
        print(f"Select {select['sira']}")
        print(f"Name: {select['name']}")
        print(f"ID: {select['id']}")
        print(f"Class: {select['class']}")

        for secenek in select["secenekler"][:15]:
            print(
                f"  {secenek['metin']} "
                f"=> {secenek['value']}"
            )

    print()
    print("API ADAYLARI")
    print("-" * 72)

    for aday in api_adaylari[:30]:
        print(aday)

    print()
    print(f"HTML: {HTML_DOSYASI}")
    print(f"JSON: {JSON_DOSYASI}")
    print("Test tamamlandı.")


if __name__ == "__main__":
    main()