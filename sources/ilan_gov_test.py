import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse
import truststore
import requests
from bs4 import BeautifulSoup


BASE_URL = "https://www.ilan.gov.tr"

ICRA_LISTE_URL = (
    BASE_URL
    + "/ilan/tum-ilanlar/icra?ats=2"
)

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_icra.html"
)

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_yapi_testi.json"
)


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin).replace("\xa0", " ").split()
    ).strip()


def ilan_numarasini_bul(adres):
    """
    ilan.gov.tr detay adresindeki ilan numarasını alır.

    Örnek:
    /ilan/2201833/uyap-e-satis-...
    sonuc:
    2201833
    """

    eslesme = re.search(
        r"/ilan/(\d+)(?:/|$)",
        adres,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def oturum_olustur():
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
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.7",
            "Cache-Control": "no-cache",
        }
    )

    return oturum


def sayfayi_indir(oturum):
    print("ilan.gov.tr icra liste sayfası indiriliyor...")
    print(f"Adres: {ICRA_LISTE_URL}")

    try:
        cevap = oturum.get(
    ICRA_LISTE_URL,
    timeout=30,
    allow_redirects=True,
     verify=False,

        )
    except requests.RequestException as hata:
        print(f"BAĞLANTI HATASI: {hata}")
        return None

    print(f"HTTP durum kodu: {cevap.status_code}")
    print(f"Son adres: {cevap.url}")
    print(f"İndirilen veri: {len(cevap.content):,} bayt")

    if cevap.status_code != 200:
        print("Sayfa başarıyla indirilemedi.")
        return None

    if not cevap.encoding:
        cevap.encoding = "utf-8"

    html = cevap.text

    sayfa_metni = html.casefold()

    if "captcha" in sayfa_metni:
        print("CAPTCHA ifadesi tespit edildi.")
        print("Test durduruldu.")
        return None

    CIKTI_KLASORU.mkdir(exist_ok=True)

    HTML_DOSYASI.write_text(
        html,
        encoding="utf-8",
    )

    print(f"HTML kaydedildi: {HTML_DOSYASI}")

    return html


def detay_baglantilarini_bul(soup):
    """
    Sayfadaki gerçek ilan detay bağlantılarını bulur.
    """

    bulunanlar = []
    gorulen_numaralar = set()

    for baglanti in soup.find_all("a", href=True):
        href = temizle(
            baglanti.get("href")
        )

        tam_adres = urljoin(
            BASE_URL,
            href,
        )

        ilan_numarasi = ilan_numarasini_bul(
            urlparse(tam_adres).path
        )

        if not ilan_numarasi:
            continue

        if ilan_numarasi in gorulen_numaralar:
            continue

        gorulen_numaralar.add(
            ilan_numarasi
        )

        metin = temizle(
            baglanti.get_text(" ", strip=True)
        )

        parent = baglanti.find_parent(
            ["article", "li", "tr", "div"]
        )

        parent_metni = ""

        if parent is not None:
            parent_metni = temizle(
                parent.get_text(" ", strip=True)
            )

        bulunanlar.append(
            {
                "ilan_numarasi": ilan_numarasi,
                "baglanti_metni": metin,
                "parent_metni": parent_metni,
                "href": href,
                "tam_adres": tam_adres,
                "class": " ".join(
                    baglanti.get("class", [])
                ),
            }
        )

    return bulunanlar


def sayfalama_baglantilarini_bul(soup):
    """
    Liste sayfasındaki sayfalama bağlantılarını arar.
    """

    bulunanlar = []
    gorulen_adresler = set()

    for baglanti in soup.find_all("a", href=True):
        metin = temizle(
            baglanti.get_text(" ", strip=True)
        )

        href = temizle(
            baglanti.get("href")
        )

        tam_adres = urljoin(
            BASE_URL,
            href,
        )

        href_kucuk = href.casefold()
        class_metni = " ".join(
            baglanti.get("class", [])
        ).casefold()

        sayfalama_olabilir = (
            metin.isdigit()
            or "page=" in href_kucuk
            or "sayfa=" in href_kucuk
            or "/page/" in href_kucuk
            or "pagination" in class_metni
            or "page-link" in class_metni
            or metin in {
                ">",
                ">>",
                "›",
                "»",
                "Sonraki",
                "İleri",
            }
        )

        if not sayfalama_olabilir:
            continue

        if tam_adres in gorulen_adresler:
            continue

        gorulen_adresler.add(
            tam_adres
        )

        bulunanlar.append(
            {
                "metin": metin,
                "href": href,
                "tam_adres": tam_adres,
                "class": " ".join(
                    baglanti.get("class", [])
                ),
                "id": temizle(
                    baglanti.get("id")
                ),
                "onclick": temizle(
                    baglanti.get("onclick")
                ),
            }
        )

    return bulunanlar


def formlari_bul(soup):
    """
    Arama veya sayfalama formlarını listeler.
    """

    formlar = []

    for sira, form in enumerate(
        soup.find_all("form"),
        start=1,
    ):
        alanlar = []

        for alan in form.find_all(
            [
                "input",
                "select",
                "button",
                "textarea",
            ]
        ):
            alanlar.append(
                {
                    "etiket": alan.name,
                    "name": temizle(
                        alan.get("name")
                    ),
                    "id": temizle(
                        alan.get("id")
                    ),
                    "type": temizle(
                        alan.get("type")
                    ),
                    "value": temizle(
                        alan.get("value")
                    ),
                    "metin": temizle(
                        alan.get_text(
                            " ",
                            strip=True,
                        )
                    ),
                }
            )

        formlar.append(
            {
                "sira": sira,
                "id": temizle(
                    form.get("id")
                ),
                "class": " ".join(
                    form.get("class", [])
                ),
                "method": temizle(
                    form.get("method", "GET")
                ).upper(),
                "action": urljoin(
                    BASE_URL,
                    temizle(
                        form.get("action")
                    ),
                ),
                "alanlar": alanlar,
            }
        )

    return formlar


def muhtemel_veri_adreslerini_bul(html):
    """
    HTML ve JavaScript içinde olası API/AJAX adreslerini arar.
    """

    desenler = [
        r"""["']([^"']*(?:api|ajax)[^"']*)["']""",
        r"""["']([^"']*(?:liste|list)[^"']*)["']""",
        r"""["']([^"']*(?:search|arama)[^"']*)["']""",
        r"""url\s*:\s*["']([^"']+)["']""",
        r"""fetch\(\s*["']([^"']+)["']""",
    ]

    bulunanlar = set()

    for desen in desenler:
        for eslesme in re.findall(
            desen,
            html,
            flags=re.IGNORECASE,
        ):
            adres = temizle(eslesme)

            if not adres:
                continue

            if len(adres) > 500:
                continue

            bulunanlar.add(adres)

    return sorted(bulunanlar)


def main():
    print("=" * 72)
    print("ilan.gov.tr BAĞLANTI VE YAPI TESTİ")
    print("=" * 72)
    print("Bu test veritabanını değiştirmez.")

    oturum = oturum_olustur()
    html = sayfayi_indir(oturum)

    if html is None:
        raise SystemExit(1)

    soup = BeautifulSoup(
        html,
        "lxml",
    )

    sayfa_basligi = (
        temizle(
            soup.title.get_text(
                " ",
                strip=True,
            )
        )
        if soup.title
        else ""
    )

    tablolar = soup.find_all("table")

    detay_baglantilari = (
        detay_baglantilarini_bul(soup)
    )

    sayfalama_baglantilari = (
        sayfalama_baglantilarini_bul(soup)
    )

    formlar = formlari_bul(soup)

    veri_adresleri = (
        muhtemel_veri_adreslerini_bul(html)
    )

    sonuc = {
        "sayfa_basligi": sayfa_basligi,
        "http_adresi": ICRA_LISTE_URL,
        "html_bayt": len(
            html.encode("utf-8")
        ),
        "tablo_sayisi": len(tablolar),
        "detay_baglantisi_sayisi": len(
            detay_baglantilari
        ),
        "ilk_20_detay_baglantisi": (
            detay_baglantilari[:20]
        ),
        "sayfalama_baglantilari": (
            sayfalama_baglantilari
        ),
        "formlar": formlar,
        "muhtemel_veri_adresleri": (
            veri_adresleri[:100]
        ),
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
    print(f"Sayfa başlığı: {sayfa_basligi}")
    print(f"Tablo sayısı: {len(tablolar)}")
    print(
        "Bulunan detay bağlantısı: "
        f"{len(detay_baglantilari)}"
    )
    print(
        "Bulunan sayfalama bağlantısı: "
        f"{len(sayfalama_baglantilari)}"
    )
    print(f"Form sayısı: {len(formlar)}")
    print(
        "Muhtemel veri adresi: "
        f"{len(veri_adresleri)}"
    )

    print()
    print("İLK DETAY BAĞLANTILARI")
    print("-" * 72)

    for kayit in detay_baglantilari[:10]:
        print()
        print(
            f"İlan no: "
            f"{kayit['ilan_numarasi']}"
        )
        print(
            f"Metin: "
            f"{kayit['baglanti_metni']}"
        )
        print(
            f"Adres: "
            f"{kayit['tam_adres']}"
        )
        print(
            f"Yakın metin: "
            f"{kayit['parent_metni'][:300]}"
        )

    print()
    print("SAYFALAMA BAĞLANTILARI")
    print("-" * 72)

    if not sayfalama_baglantilari:
        print(
            "Doğrudan sayfalama bağlantısı bulunamadı."
        )

    for kayit in sayfalama_baglantilari[:20]:
        print()
        print(f"Metin: {kayit['metin']}")
        print(f"Href: {kayit['href']}")
        print(f"Class: {kayit['class']}")
        print(f"Onclick: {kayit['onclick']}")

    print()
    print("FORMLAR")
    print("-" * 72)

    for form in formlar:
        print()
        print(f"Form {form['sira']}")
        print(f"Method: {form['method']}")
        print(f"Action: {form['action']}")
        print(f"ID: {form['id']}")
        print(f"Class: {form['class']}")

        for alan in form["alanlar"][:30]:
            print(
                "  "
                f"{alan['etiket']} | "
                f"name={alan['name']} | "
                f"id={alan['id']} | "
                f"type={alan['type']} | "
                f"value={alan['value']} | "
                f"metin={alan['metin']}"
            )

    print()
    print("MUHTEMEL API/AJAX ADRESLERİ")
    print("-" * 72)

    if not veri_adresleri:
        print(
            "Muhtemel veri adresi bulunamadı."
        )

    for adres in veri_adresleri[:30]:
        print(adres)

    print()
    print("=" * 72)
    print("Test tamamlandı.")
    print(f"HTML: {HTML_DOSYASI}")
    print(f"JSON: {JSON_DOSYASI}")
    print("Veritabanında değişiklik yapılmadı.")
    print("=" * 72)


if __name__ == "__main__":
    main()