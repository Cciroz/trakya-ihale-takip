import json
import re
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright


BASE_URL = "https://ilan.gib.gov.tr/"
HEDEF_SEHIR = "TEKİRDAĞ"

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "gib_tekirdag_liste.json"
)

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "gib_tekirdag_liste.html"
)

EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "gib_tekirdag_liste.png"
)


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin)
        .replace("\xa0", " ")
        .split()
    ).strip()


def ilan_numarasi_bul(adres):
    eslesme = re.search(
        r"[?&]ilanId=(\d+)",
        adres,
        flags=re.IGNORECASE,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def sehri_sec(sayfa):
    print("İl seçme kutusu aranıyor...")

    il_secici = sayfa.get_by_role(
        "combobox"
    ).filter(
        has_text=re.compile(
            r"İl Seçiniz",
            re.IGNORECASE,
        )
    ).first

    if il_secici.count() == 0:
        print(
            "HATA: İl Seçiniz kutusu bulunamadı."
        )
        return False

    il_secici.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(1500)

    print(
        f"{HEDEF_SEHIR} seçeneği aranıyor..."
    )

    sehir_secenegi = sayfa.get_by_role(
        "option",
        name=HEDEF_SEHIR,
        exact=True,
    )

    if sehir_secenegi.count() == 0:
        # Bazı Material UI sürümlerinde seçenekler
        # role=option yerine li olarak oluşturulabilir.
        sehir_secenegi = sayfa.locator(
            "li:visible"
        ).filter(
            has_text=re.compile(
                rf"^\s*{re.escape(HEDEF_SEHIR)}\s*$",
                re.IGNORECASE,
            )
        ).first

    if sehir_secenegi.count() == 0:
        print(
            f"HATA: {HEDEF_SEHIR} seçeneği "
            "bulunamadı."
        )
        return False

    sehir_secenegi.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(6000)

    return True


def secili_sehri_dogrula(sayfa):
    secili_alan = sayfa.get_by_role(
        "combobox"
    ).first

    if secili_alan.count() == 0:
        return False

    try:
        secili_metin = temizle(
            secili_alan.inner_text(
                timeout=3000
            )
        )
    except Exception:
        return False

    print(
        f"Filtrede görünen şehir: "
        f"{secili_metin}"
    )

    return (
        HEDEF_SEHIR.casefold()
        in secili_metin.casefold()
    )


def ilanlari_oku(sayfa):
    bulunanlar = []
    gorulen_numaralar = set()

    baglantilar = sayfa.locator(
        "a[href*='ilanId=']"
    )

    for sira in range(
        baglantilar.count()
    ):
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
        except Exception:
            continue

        if not href:
            continue

        tam_adres = urljoin(
            BASE_URL,
            href,
        )

        ilan_numarasi = ilan_numarasi_bul(
            tam_adres
        )

        if not ilan_numarasi:
            continue

        if ilan_numarasi in gorulen_numaralar:
            continue

        # Tekirdağ sorgusunda Türkiye geneli bir kayıt
        # gelirse yanlış kaydetmeyelim.
        if (
            HEDEF_SEHIR.casefold()
            not in metin.casefold()
        ):
            continue

        gorulen_numaralar.add(
            ilan_numarasi
        )

        kategori = None

        for kategori_adi in [
            "Araç",
            "Konut",
            "İşyeri",
            "Arsa",
            "Arazi",
            "Menkul",
            "Gemi",
        ]:
            if kategori_adi.casefold() in (
                metin.casefold()
            ):
                kategori = kategori_adi
                break

        bedel_eslesmesi = re.search(
            r"(?:Satışa Esas Bedel|Satış Bedeli)"
            r"\s*:\s*₺?([\d.]+,\d{2})",
            metin,
            flags=re.IGNORECASE,
        )

        tarih_eslesmesi = re.search(
            r"([12]\.\s*İhale Tarihi)"
            r"\s*:\s*(\d{1,2}\.\d{1,2}\.\d{4})",
            metin,
            flags=re.IGNORECASE,
        )

        bulunanlar.append(
            {
                "ilan_numarasi": ilan_numarasi,
                "sehir": "Tekirdağ",
                "kategori": kategori,
                "kart_metni": metin,
                "bedel_metni": (
                    bedel_eslesmesi.group(1)
                    if bedel_eslesmesi
                    else None
                ),
                "ihale_asamasi": (
                    tarih_eslesmesi.group(1)
                    if tarih_eslesmesi
                    else None
                ),
                "ihale_tarihi": (
                    tarih_eslesmesi.group(2)
                    if tarih_eslesmesi
                    else None
                ),
                "adres": tam_adres,
            }
        )

    return bulunanlar


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print("GİB TEKİRDAĞ FİLTRE TESTİ")
    print("=" * 72)
    print(
        "Veritabanında değişiklik yapılmayacak."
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
        )

        sayfa = baglam.new_page()

        try:
            cevap = sayfa.goto(
                BASE_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            if cevap is not None:
                print(
                    f"HTTP kodu: {cevap.status}"
                )

            sayfa.wait_for_timeout(10000)

            if not sehri_sec(sayfa):
                raise RuntimeError(
                    "Tekirdağ seçilemedi."
                )

            if not secili_sehri_dogrula(
                sayfa
            ):
                raise RuntimeError(
                    "Tekirdağ filtresi doğrulanamadı."
                )

            sayfa.wait_for_timeout(5000)

            ilanlar = ilanlari_oku(
                sayfa
            )

            HTML_DOSYASI.write_text(
                sayfa.content(),
                encoding="utf-8",
            )

            sayfa.screenshot(
                path=str(EKRAN_GORUNTUSU),
                full_page=True,
            )

            sonuc = {
                "sehir": "Tekirdağ",
                "ilan_sayisi": len(ilanlar),
                "ilanlar": ilanlar,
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
            print(
                f"Tekirdağ ilan sayısı: "
                f"{len(ilanlar)}"
            )

            for ilan in ilanlar[:10]:
                print()
                print(
                    f"İlan no: "
                    f"{ilan['ilan_numarasi']}"
                )
                print(
                    f"Kategori: "
                    f"{ilan['kategori']}"
                )
                print(
                    f"Bedel: "
                    f"{ilan['bedel_metni']}"
                )
                print(
                    f"İhale: "
                    f"{ilan['ihale_tarihi']}"
                )
                print(
                    f"Adres: "
                    f"{ilan['adres']}"
                )
                print(
                    f"Metin: "
                    f"{ilan['kart_metni'][:250]}"
                )

            print()
            print(f"JSON: {JSON_DOSYASI}")
            print(f"HTML: {HTML_DOSYASI}")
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