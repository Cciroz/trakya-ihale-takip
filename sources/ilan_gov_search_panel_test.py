import json
from pathlib import Path

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)
from playwright.sync_api import sync_playwright


LISTE_URL = (
    "https://www.ilan.gov.tr/"
    "ilan/tum-ilanlar/icra?ats=2"
)

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_arama_paneli.html"
)

EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "ilan_gov_arama_paneli.png"
)

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_arama_paneli.json"
)


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin).replace("\xa0", " ").split()
    ).strip()


def locator_bilgileri(locator):
    sonuclar = []

    adet = locator.count()

    for sira in range(adet):
        eleman = locator.nth(sira)

        try:
            sonuclar.append(
                {
                    "sira": sira + 1,
                    "etiket": eleman.evaluate(
                        "(element) => element.tagName"
                    ),
                    "metin": temizle(
                        eleman.inner_text(
                            timeout=3000
                        )
                    ),
                    "name": temizle(
                        eleman.get_attribute(
                            "name"
                        )
                    ),
                    "id": temizle(
                        eleman.get_attribute(
                            "id"
                        )
                    ),
                    "type": temizle(
                        eleman.get_attribute(
                            "type"
                        )
                    ),
                    "placeholder": temizle(
                        eleman.get_attribute(
                            "placeholder"
                        )
                    ),
                    "class": temizle(
                        eleman.get_attribute(
                            "class"
                        )
                    ),
                    "role": temizle(
                        eleman.get_attribute(
                            "role"
                        )
                    ),
                    "aria_label": temizle(
                        eleman.get_attribute(
                            "aria-label"
                        )
                    ),
                }
            )

        except Exception as hata:
            sonuclar.append(
                {
                    "sira": sira + 1,
                    "hata": str(hata),
                }
            )

    return sonuclar


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print("ilan.gov.tr İLAN ARA PANELİ TESTİ")
    print("=" * 72)
    print(
        "Bu test veritabanını değiştirmez."
    )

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
                    "HTTP durum kodu: "
                    f"{cevap.status}"
                )

            sayfa.wait_for_timeout(10000)

            print(
                "İlan Ara düğmesi aranıyor..."
            )

            arama_dugmesi = sayfa.locator(
                "a.search-button, "
                "button.search-button, "
                "a:has-text('İlan Ara'), "
                "button:has-text('İlan Ara')"
            ).first

            if arama_dugmesi.count() == 0:
                print(
                    "HATA: İlan Ara düğmesi "
                    "bulunamadı."
                )
                raise SystemExit(1)

            print(
                "İlan Ara düğmesi bulundu."
            )

            arama_dugmesi.click(
                timeout=15000
            )

            print(
                "Arama panelinin açılması "
                "bekleniyor..."
            )

            sayfa.wait_for_timeout(3000)

            html = sayfa.content()

            HTML_DOSYASI.write_text(
                html,
                encoding="utf-8",
            )

            sayfa.screenshot(
                path=str(EKRAN_GORUNTUSU),
                full_page=True,
            )

            inputlar = locator_bilgileri(
                sayfa.locator(
                    "input:visible"
                )
            )

            selectler = locator_bilgileri(
                sayfa.locator(
                    "select:visible"
                )
            )

            butonlar = locator_bilgileri(
                sayfa.locator(
                    "button:visible"
                )
            )

            comboboxlar = locator_bilgileri(
                sayfa.locator(
                    "[role='combobox']:visible"
                )
            )

            checkboxlar = locator_bilgileri(
                sayfa.locator(
                    "input[type='checkbox']:visible"
                )
            )

            gorunen_metin = temizle(
                sayfa.locator(
                    "body"
                ).inner_text()
            )

            hedef_sehirler = [
                "Edirne",
                "Kırklareli",
                "Tekirdağ",
                "Çanakkale",
                "Balıkesir",
            ]

            gorunen_sehirler = [
                sehir
                for sehir in hedef_sehirler
                if sehir.casefold()
                in gorunen_metin.casefold()
            ]

            sonuc = {
                "son_adres": sayfa.url,
                "sayfa_basligi": (
                    sayfa.title()
                ),
                "inputlar": inputlar,
                "selectler": selectler,
                "butonlar": butonlar,
                "comboboxlar": comboboxlar,
                "checkboxlar": checkboxlar,
                "gorunen_hedef_sehirler": (
                    gorunen_sehirler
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
            print("ARAMA PANELİ SONUCU")
            print("=" * 72)
            print(
                f"Görünen input: "
                f"{len(inputlar)}"
            )
            print(
                f"Görünen select: "
                f"{len(selectler)}"
            )
            print(
                f"Görünen combobox: "
                f"{len(comboboxlar)}"
            )
            print(
                f"Görünen checkbox: "
                f"{len(checkboxlar)}"
            )
            print(
                f"Görünen buton: "
                f"{len(butonlar)}"
            )
            print(
                "HTML içinde görünen hedef "
                f"şehirler: {gorunen_sehirler}"
            )

            print()
            print("GÖRÜNEN INPUTLAR")
            print("-" * 72)

            for alan in inputlar:
                print(
                    f"{alan.get('sira')}. "
                    f"name={alan.get('name')} | "
                    f"id={alan.get('id')} | "
                    f"type={alan.get('type')} | "
                    f"placeholder="
                    f"{alan.get('placeholder')} | "
                    f"class={alan.get('class')}"
                )

            print()
            print("GÖRÜNEN SELECTLER")
            print("-" * 72)

            for alan in selectler:
                print(
                    f"{alan.get('sira')}. "
                    f"name={alan.get('name')} | "
                    f"id={alan.get('id')} | "
                    f"class={alan.get('class')}"
                )

            print()
            print("GÖRÜNEN COMBOBOXLAR")
            print("-" * 72)

            for alan in comboboxlar:
                print(
                    f"{alan.get('sira')}. "
                    f"etiket={alan.get('etiket')} | "
                    f"name={alan.get('name')} | "
                    f"id={alan.get('id')} | "
                    f"placeholder="
                    f"{alan.get('placeholder')} | "
                    f"aria-label="
                    f"{alan.get('aria_label')} | "
                    f"class={alan.get('class')}"
                )

            print()
            print("GÖRÜNEN BUTONLAR")
            print("-" * 72)

            for alan in butonlar:
                print(
                    f"{alan.get('sira')}. "
                    f"metin={alan.get('metin')} | "
                    f"id={alan.get('id')} | "
                    f"class={alan.get('class')}"
                )

            print()
            print(f"HTML: {HTML_DOSYASI}")
            print(
                "Ekran görüntüsü: "
                f"{EKRAN_GORUNTUSU}"
            )
            print(f"JSON: {JSON_DOSYASI}")

            input(
                "\nAçılan paneli kontrol et. "
                "Tarayıcıyı kapatmak için "
                "Enter'a bas..."
            )

        except PlaywrightTimeoutError as hata:
            print(
                "Playwright zaman aşımı:"
            )
            print(str(hata))

        finally:
            tarayici.close()


if __name__ == "__main__":
    main()
    