import json
import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)
from playwright.sync_api import sync_playwright


BASE_URL = "https://www.ilan.gov.tr"

LISTE_URL = (
    "https://www.ilan.gov.tr/"
    "ilan/tum-ilanlar/icra?ats=2"
)

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tarayıcı.html"
)

EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "ilan_gov_tarayıcı.png"
)

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tarayıcı_testi.json"
)


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin).replace("\xa0", " ").split()
    ).strip()


def ilan_numarasi_bul(adres):
    eslesme = re.search(
        r"/ilan/(\d+)(?:/|$)",
        adres,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def detay_baglantilarini_bul(html):
    soup = BeautifulSoup(html, "lxml")

    ilanlar = []
    gorulen_numaralar = set()

    for baglanti in soup.find_all("a", href=True):
        href = temizle(baglanti.get("href"))
        tam_adres = urljoin(BASE_URL, href)

        ilan_numarasi = ilan_numarasi_bul(
            tam_adres
        )

        if not ilan_numarasi:
            continue

        if ilan_numarasi in gorulen_numaralar:
            continue

        gorulen_numaralar.add(ilan_numarasi)

        yakin_eleman = baglanti.find_parent(
            ["article", "li", "tr", "div"]
        )

        yakin_metin = ""

        if yakin_eleman is not None:
            yakin_metin = temizle(
                yakin_eleman.get_text(
                    " ",
                    strip=True,
                )
            )

        ilanlar.append(
            {
                "ilan_numarasi": ilan_numarasi,
                "metin": temizle(
                    baglanti.get_text(
                        " ",
                        strip=True,
                    )
                ),
                "yakin_metin": yakin_metin,
                "adres": tam_adres,
            }
        )

    return ilanlar


def engel_var_mi(sayfa_metni):
    metin = sayfa_metni.casefold()

    engel_ifadeleri = [
        "captcha",
        "robot olmadığınızı",
        "robot olmadiginizi",
        "erişim engellendi",
        "erisim engellendi",
        "access denied",
        "çok fazla istek",
        "too many requests",
    ]

    return [
        ifade
        for ifade in engel_ifadeleri
        if ifade in metin
    ]


def main():
    CIKTI_KLASORU.mkdir(exist_ok=True)

    print("=" * 72)
    print("ilan.gov.tr PLAYWRIGHT TARAYICI TESTİ")
    print("=" * 72)
    print("Veritabanında değişiklik yapılmaz.")
    print(f"Adres: {LISTE_URL}")

    with sync_playwright() as playwright:
        tarayici = playwright.chromium.launch(
            headless=False,
        )

        baglam = tarayici.new_context(
            locale="tr-TR",
            timezone_id="Europe/Istanbul",
            viewport={
                "width": 1440,
                "height": 1000,
            },
            ignore_https_errors=True,
        )

        sayfa = baglam.new_page()

        try:
            cevap = sayfa.goto(
                LISTE_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            if cevap is not None:
                print(
                    "İlk HTTP durum kodu: "
                    f"{cevap.status}"
                )

            print("JavaScript yüklenmesi bekleniyor...")

            sayfa.wait_for_timeout(10000)

            try:
                sayfa.wait_for_load_state(
                    "networkidle",
                    timeout=30000,
                )
            except PlaywrightTimeoutError:
                print(
                    "Ağ tamamen durmadı, mevcut "
                    "sayfa üzerinden devam ediliyor."
                )

            son_adres = sayfa.url
            baslik = sayfa.title()
            html = sayfa.content()
            gorunen_metin = temizle(
                sayfa.locator("body").inner_text()
            )

            sayfa.screenshot(
                path=str(EKRAN_GORUNTUSU),
                full_page=True,
            )

            HTML_DOSYASI.write_text(
                html,
                encoding="utf-8",
            )

            bulunan_engeller = engel_var_mi(
                gorunen_metin
            )

            captcha_ifadesi = any(
                "captcha" in ifade
                or "robot" in ifade
                for ifade in bulunan_engeller
            )

            if captcha_ifadesi:
                print()
                print(
                    "CAPTCHA veya robot kontrolü "
                    "tespit edildi."
                )
                print(
                    "Kontrol aşılmaya çalışılmayacak."
                )

            ilanlar = detay_baglantilarini_bul(
                html
            )

            sonuc = {
                "ilk_http_kodu": (
                    cevap.status
                    if cevap is not None
                    else None
                ),
                "son_adres": son_adres,
                "sayfa_basligi": baslik,
                "html_bayt": len(
                    html.encode("utf-8")
                ),
                "gorunen_metin_uzunlugu": len(
                    gorunen_metin
                ),
                "engel_ifadeleri": bulunan_engeller,
                "ilan_sayisi": len(ilanlar),
                "ilk_20_ilan": ilanlar[:20],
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
            print("=" * 72)
            print("TEST SONUCU")
            print("=" * 72)
            print(f"Son adres: {son_adres}")
            print(f"Sayfa başlığı: {baslik}")
            print(
                f"Son HTML büyüklüğü: "
                f"{len(html.encode('utf-8')):,} bayt"
            )
            print(
                f"Görünen metin uzunluğu: "
                f"{len(gorunen_metin):,} karakter"
            )
            print(
                f"Engel ifadeleri: "
                f"{bulunan_engeller}"
            )
            print(
                f"Bulunan ilan bağlantısı: "
                f"{len(ilanlar)}"
            )

            for ilan in ilanlar[:5]:
                print()
                print(
                    f"İlan no: "
                    f"{ilan['ilan_numarasi']}"
                )
                print(
                    f"Metin: "
                    f"{ilan['metin']}"
                )
                print(
                    f"Adres: "
                    f"{ilan['adres']}"
                )
                print(
                    f"Yakın metin: "
                    f"{ilan['yakin_metin'][:300]}"
                )

            print()
            print(f"HTML: {HTML_DOSYASI}")
            print(
                f"Ekran görüntüsü: "
                f"{EKRAN_GORUNTUSU}"
            )
            print(f"JSON: {JSON_DOSYASI}")

            input(
                "\nTarayıcıyı kapatmak için "
                "Enter'a bas..."
            )

        finally:
            tarayici.close()


if __name__ == "__main__":
    main()