import json
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)
from playwright.sync_api import sync_playwright


BASE_URL = "https://ilan.gib.gov.tr/"

HEDEF_SEHIRLER = [
    "Edirne",
    "Kırklareli",
    "Tekirdağ",
    "Çanakkale",
    "Balıkesir",
]

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "gib_tarayıcı.html"
)

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "gib_tarayıcı_testi.json"
)

EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "gib_tarayıcı.png"
)


def temizle(metin):
    """
    Gereksiz boşlukları temizler.
    """

    if metin is None:
        return ""

    return " ".join(
        str(metin)
        .replace("\xa0", " ")
        .split()
    ).strip()


def elemanlari_oku(locator):
    """
    Verilen Playwright locator içindeki
    elemanların temel özelliklerini okur.
    """

    sonuclar = []

    for sira in range(locator.count()):
        eleman = locator.nth(sira)

        try:
            bilgi = eleman.evaluate(
                """
                element => ({
                    tag: element.tagName,
                    text: element.innerText || "",
                    id: element.id || "",
                    name:
                        element.getAttribute("name") || "",
                    type:
                        element.getAttribute("type") || "",
                    value:
                        element.getAttribute("value") || "",
                    className: element.className || "",
                    role:
                        element.getAttribute("role") || "",
                    placeholder:
                        element.getAttribute(
                            "placeholder"
                        ) || "",
                    href:
                        element.getAttribute("href") || ""
                })
                """
            )

            bilgi["text"] = temizle(
                bilgi.get("text")
            )

            sonuclar.append(bilgi)

        except Exception:
            continue

    return sonuclar


def ilan_baglantilarini_bul(sayfa):
    """
    Görünen bağlantılar içinden muhtemel
    ilan detay bağlantılarını bulur.
    """

    sonuclar = []
    gorulen_adresler = set()

    baglantilar = sayfa.locator(
        "a:visible"
    )

    for sira in range(baglantilar.count()):
        baglanti = baglantilar.nth(sira)

        try:
            href = temizle(
                baglanti.get_attribute("href")
            )

            metin = temizle(
                baglanti.inner_text(
                    timeout=2000
                )
            )

            class_metni = temizle(
                baglanti.get_attribute("class")
            )

        except Exception:
            continue

        if not href:
            continue

        birlesik = (
            f"{href} {metin} {class_metni}"
        ).casefold()

        if not any(
            ifade in birlesik
            for ifade in [
                "ilan",
                "detay",
                "detail",
            ]
        ):
            continue

        tam_adres = urljoin(
            BASE_URL,
            href,
        )

        if tam_adres in gorulen_adresler:
            continue

        gorulen_adresler.add(tam_adres)

        sonuclar.append(
            {
                "metin": metin,
                "href": href,
                "tam_adres": tam_adres,
                "class": class_metni,
            }
        )

    return sonuclar


def engel_var_mi(body_metni):
    """
    CAPTCHA veya erişim kısıtlaması metni arar.
    """

    metin = body_metni.casefold()

    engel_ifadeleri = [
        "captcha",
        "robot olmadığınızı",
        "robot olmadiginizi",
        "access denied",
        "erişim engellendi",
        "erisim engellendi",
        "too many requests",
        "çok fazla istek",
    ]

    return [
        ifade
        for ifade in engel_ifadeleri
        if ifade in metin
    ]


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print("GİB PLAYWRIGHT TARAYICI TESTİ")
    print("=" * 72)
    print(
        "Veritabanında değişiklik yapılmayacak."
    )
    print(f"Adres: {BASE_URL}")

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
        )

        sayfa = baglam.new_page()

        try:
            cevap = sayfa.goto(
                BASE_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            http_kodu = (
                cevap.status
                if cevap is not None
                else None
            )

            print(
                f"İlk HTTP durum kodu: "
                f"{http_kodu}"
            )

            print(
                "JavaScript içeriği bekleniyor..."
            )

            sayfa.wait_for_timeout(10000)

            try:
                sayfa.wait_for_load_state(
                    "networkidle",
                    timeout=30000,
                )

            except PlaywrightTimeoutError:
                print(
                    "Ağ tamamen durmadı. "
                    "Mevcut sayfayla devam ediliyor."
                )

            son_adres = sayfa.url
            sayfa_basligi = sayfa.title()
            html = sayfa.content()

            body_metni = temizle(
                sayfa.locator(
                    "body"
                ).inner_text(
                    timeout=10000
                )
            )

            bulunan_engeller = engel_var_mi(
                body_metni
            )

            HTML_DOSYASI.write_text(
                html,
                encoding="utf-8",
            )

            sayfa.screenshot(
                path=str(EKRAN_GORUNTUSU),
                full_page=True,
            )

            selectler = elemanlari_oku(
                sayfa.locator(
                    "select:visible"
                )
            )

            inputlar = elemanlari_oku(
                sayfa.locator(
                    "input:visible"
                )
            )

            butonlar = elemanlari_oku(
                sayfa.locator(
                    "button:visible"
                )
            )

            comboboxlar = elemanlari_oku(
                sayfa.locator(
                    "[role='combobox']:visible"
                )
            )

            ilan_baglantilari = (
                ilan_baglantilarini_bul(
                    sayfa
                )
            )

            gorunen_sehirler = [
                sehir
                for sehir in HEDEF_SEHIRLER
                if sehir.casefold()
                in body_metni.casefold()
            ]

            sonuc = {
                "http_kodu": http_kodu,
                "son_adres": son_adres,
                "sayfa_basligi": sayfa_basligi,
                "html_bayt": len(
                    html.encode("utf-8")
                ),
                "body_karakter": len(body_metni),
                "engel_ifadeleri": bulunan_engeller,
                "select_sayisi": len(selectler),
                "input_sayisi": len(inputlar),
                "buton_sayisi": len(butonlar),
                "combobox_sayisi": len(comboboxlar),
                "ilan_baglantisi_sayisi": len(
                    ilan_baglantilari
                ),
                "gorunen_hedef_sehirler": (
                    gorunen_sehirler
                ),
                "selectler": selectler,
                "inputlar": inputlar,
                "butonlar": butonlar,
                "comboboxlar": comboboxlar,
                "ilan_baglantilari": (
                    ilan_baglantilari[:30]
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
            print("=" * 72)
            print("TEST SONUCU")
            print("=" * 72)
            print(f"Son adres: {son_adres}")
            print(
                f"Sayfa başlığı: "
                f"{sayfa_basligi}"
            )
            print(
                f"HTML büyüklüğü: "
                f"{len(html.encode('utf-8')):,} bayt"
            )
            print(
                f"Görünen metin: "
                f"{len(body_metni):,} karakter"
            )
            print(
                f"Engel ifadeleri: "
                f"{bulunan_engeller}"
            )
            print(
                f"Görünen select: "
                f"{len(selectler)}"
            )
            print(
                f"Görünen input: "
                f"{len(inputlar)}"
            )
            print(
                f"Görünen combobox: "
                f"{len(comboboxlar)}"
            )
            print(
                f"Görünen buton: "
                f"{len(butonlar)}"
            )
            print(
                f"Bulunan ilan bağlantısı: "
                f"{len(ilan_baglantilari)}"
            )
            print(
                f"Görünen hedef şehirler: "
                f"{gorunen_sehirler}"
            )

            print()
            print("SELECTLER")
            print("-" * 72)

            if not selectler:
                print(
                    "Görünen normal select bulunamadı."
                )

            for kayit in selectler:
                print(kayit)

            print()
            print("INPUTLAR")
            print("-" * 72)

            if not inputlar:
                print(
                    "Görünen input bulunamadı."
                )

            for kayit in inputlar:
                print(kayit)

            print()
            print("COMBOBOXLAR")
            print("-" * 72)

            if not comboboxlar:
                print(
                    "Görünen combobox bulunamadı."
                )

            for kayit in comboboxlar:
                print(kayit)

            print()
            print("GÖRÜNEN BUTONLAR")
            print("-" * 72)

            for kayit in butonlar:
                print(kayit)

            print()
            print("İLK İLAN BAĞLANTILARI")
            print("-" * 72)

            if not ilan_baglantilari:
                print(
                    "İlan bağlantısı bulunamadı."
                )

            for kayit in ilan_baglantilari[:10]:
                print(kayit)

            print()
            print(f"HTML: {HTML_DOSYASI}")
            print(f"JSON: {JSON_DOSYASI}")
            print(
                f"Ekran görüntüsü: "
                f"{EKRAN_GORUNTUSU}"
            )

            input(
                "\nTarayıcıyı kapatmak için "
                "Enter'a bas..."
            )

        finally:
            tarayici.close()


if __name__ == "__main__":
    main()