import json
import re
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)
from playwright.sync_api import sync_playwright


BASE_URL = "https://ilan.gib.gov.tr/"

HEDEF_SEHIR = "EDİRNE"
HEDEF_IHALE_TURU = "1. İhale"
HEDEF_ASAMA = "1"

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "gib_edirne_1_ihale_test.json"
)

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "gib_edirne_1_ihale_test.html"
)

EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "gib_edirne_1_ihale_test.png"
)


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin)
        .replace("\xa0", " ")
        .split()
    ).strip()


def sade_metin(metin):
    metin = temizle(metin).casefold()

    return metin.translate(
        str.maketrans(
            {
                "ı": "i",
                "İ": "i",
                "ş": "s",
                "ğ": "g",
                "ü": "u",
                "ö": "o",
                "ç": "c",
            }
        )
    )


def ilan_numarasi_bul(adres):
    eslesme = re.search(
        r"[?&]ilanId=(\d+)",
        adres,
        flags=re.IGNORECASE,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def combobox_metinlerini_oku(sayfa):
    kutular = sayfa.get_by_role(
        "combobox"
    )

    metinler = []

    for sira in range(
        kutular.count()
    ):
        kutu = kutular.nth(sira)

        try:
            if not kutu.is_visible():
                continue

            metinler.append(
                temizle(
                    kutu.inner_text(
                        timeout=2000
                    )
                )
            )

        except Exception:
            continue

    return metinler


def acik_listeden_sec(
    sayfa,
    secenek_metni,
):
    """
    Açık Material UI listesinden tam eşleşen
    seçeneği Türkçe karakterlerden etkilenmeden seçer.
    """

    beklenen = sade_metin(
        secenek_metni
    )

    adaylar = sayfa.locator(
        "[role='option']:visible, "
        "li[role='option']:visible, "
        "li.MuiMenuItem-root:visible"
    )

    gorunenler = []

    for sira in range(
        adaylar.count()
    ):
        aday = adaylar.nth(sira)

        try:
            metin = temizle(
                aday.inner_text(
                    timeout=1500
                )
            )

        except Exception:
            continue

        if not metin:
            continue

        gorunenler.append(
            metin
        )

        if sade_metin(metin) != beklenen:
            continue

        aday.click(
            timeout=10000,
            force=True,
        )

        return

    raise RuntimeError(
        f"Seçenek bulunamadı: {secenek_metni}. "
        f"Görünen seçenekler: {gorunenler}"
    )


def il_sec(sayfa):
    """
    İlk combobox olan İl alanından Edirne'yi seçer.
    """

    kutular = sayfa.get_by_role(
        "combobox"
    )

    if kutular.count() < 4:
        raise RuntimeError(
            "Beklenen dört filtre kutusu bulunamadı. "
            f"Bulunan: {kutular.count()}"
        )

    il_kutusu = kutular.nth(0)

    ilk_metin = temizle(
        il_kutusu.inner_text(
            timeout=2000
        )
    )

    print(
        f"İl kutusunun ilk değeri: {ilk_metin}"
    )

    il_kutusu.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(700)

    acik_listeden_sec(
        sayfa,
        HEDEF_SEHIR,
    )

    # React'ın seçimi işlemesi için kısa bekleme.
    sayfa.wait_for_timeout(1200)

    # Locator yeniden çözümlenir; eski DOM elemanı kullanılmaz.
    kutular = sayfa.get_by_role(
        "combobox"
    )

    secili_il = temizle(
        kutular.nth(0).inner_text(
            timeout=3000
        )
    )

    print(
        f"İl seçiminden hemen sonra: {secili_il}"
    )

    if (
        sade_metin(HEDEF_SEHIR)
        != sade_metin(secili_il)
    ):
        raise RuntimeError(
            "Edirne seçimi uygulanmadı. "
            f"Görünen: {secili_il}"
        )


def ihale_turu_sec(sayfa):
    """
    Dördüncü combobox olan İhale Türü alanından
    1. İhale seçeneğini seçer.
    """

    kutular = sayfa.get_by_role(
        "combobox"
    )

    if kutular.count() < 4:
        raise RuntimeError(
            "İhale türü seçiminde dört kutu bulunamadı."
        )

    # Şehir hâlâ seçili mi?
    mevcut_il = temizle(
        kutular.nth(0).inner_text(
            timeout=2000
        )
    )

    print(
        f"İhale türü öncesinde il: {mevcut_il}"
    )

    if (
        sade_metin(HEDEF_SEHIR)
        != sade_metin(mevcut_il)
    ):
        raise RuntimeError(
            "İhale türü seçilmeden önce şehir sıfırlandı. "
            f"Görünen: {mevcut_il}"
        )

    tur_kutusu = kutular.nth(3)

    tur_kutusu.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(700)

    acik_listeden_sec(
        sayfa,
        HEDEF_IHALE_TURU,
    )

    sayfa.wait_for_timeout(1200)

    kutular = sayfa.get_by_role(
        "combobox"
    )

    secili_il = temizle(
        kutular.nth(0).inner_text(
            timeout=2000
        )
    )

    secili_tur = temizle(
        kutular.nth(3).inner_text(
            timeout=2000
        )
    )

    print(
        f"İhale türünden sonra il: {secili_il}"
    )
    print(
        f"Seçili ihale türü: {secili_tur}"
    )

    if (
        sade_metin(HEDEF_SEHIR)
        != sade_metin(secili_il)
    ):
        raise RuntimeError(
            "İhale türü seçilirken şehir sıfırlandı. "
            f"Görünen: {secili_il}"
        )

    if (
        sade_metin(HEDEF_IHALE_TURU)
        != sade_metin(secili_tur)
    ):
        raise RuntimeError(
            "1. İhale seçimi uygulanmadı. "
            f"Görünen: {secili_tur}"
        )


def ara_butonunu_bul(sayfa):
    """
    İl combobox'ı ile aynı filtre alanındaki
    submit düğmesini bulur.
    """

    il_kutusu = sayfa.get_by_role(
        "combobox"
    ).nth(0)

    # İl kutusundan yukarı çıkarak submit düğmesi
    # içeren en yakın üst elemanı bul.
    panel = il_kutusu.locator(
        "xpath=ancestor::*["
        ".//button[@type='submit']"
        "][1]"
    )

    if panel.count() > 0:
        butonlar = panel.locator(
            "button[type='submit']:visible"
        )

        if butonlar.count() > 0:
            return butonlar.last

    # Yedek yöntem: görünür submit düğmelerinin özelliklerini
    # inceleyip filtre alanına en yakın olanı seç.
    butonlar = sayfa.locator(
        "button[type='submit']:visible"
    )

    if butonlar.count() == 0:
        return None

    return butonlar.last


def ara_butonuna_bas(sayfa):
    kutular = sayfa.get_by_role(
        "combobox"
    )

    secili_il = temizle(
        kutular.nth(0).inner_text(
            timeout=2000
        )
    )

    secili_tur = temizle(
        kutular.nth(3).inner_text(
            timeout=2000
        )
    )

    print(
        "Ara öncesi filtreler: "
        f"İl={secili_il} | Tür={secili_tur}"
    )

    if (
        sade_metin(HEDEF_SEHIR)
        != sade_metin(secili_il)
    ):
        raise RuntimeError(
            "Ara öncesinde Edirne seçili değil."
        )

    if (
        sade_metin(HEDEF_IHALE_TURU)
        != sade_metin(secili_tur)
    ):
        raise RuntimeError(
            "Ara öncesinde 1. İhale seçili değil."
        )

    buton = ara_butonunu_bul(
        sayfa
    )

    if buton is None:
        raise RuntimeError(
            "Ara düğmesi bulunamadı."
        )

    bilgi = buton.evaluate(
        """
        element => ({
            type: element.getAttribute("type"),
            text: element.innerText || "",
            ariaLabel:
                element.getAttribute("aria-label") || "",
            title:
                element.getAttribute("title") || "",
            html:
                element.outerHTML.slice(0, 600)
        })
        """
    )

    print(
        f"Tıklanacak Ara düğmesi: {bilgi}"
    )

    buton.scroll_into_view_if_needed()

    buton.click(
        timeout=10000,
        force=True,
    )

    # Sonuçların gelmesi için bekle.
    sayfa.wait_for_timeout(7000)


def kategori_bilgisi_bul(kart_metni):
    metin = sade_metin(
        kart_metni
    )

    if "arac" in metin:
        return {
            "kategori": "arac",
            "kategori_adi": "Araç",
        }

    if any(
        kelime in metin
        for kelime in [
            "arsa arazi",
            "arsa",
            "arazi",
        ]
    ):
        return {
            "kategori": "arsa",
            "kategori_adi": "Arsa ve Arazi",
        }

    if any(
        kelime in metin
        for kelime in [
            "konut isyeri",
            "konut",
            "isyeri",
            "is yeri",
        ]
    ):
        return {
            "kategori": "konut",
            "kategori_adi": "Konut ve İşyeri",
        }

    return None


def ilk_sayfadaki_ilanlari_oku(sayfa):
    """
    Yalnızca ilk sonuç sayfasını okur.
    Pazarlık, Menkul ve Gemi alınmaz.
    """

    baglantilar = sayfa.locator(
        "a[href*='ilanId=']"
    )

    print(
        f"Ham ilan bağlantısı: {baglantilar.count()}"
    )

    ilanlar = []
    gorulenler = set()

    for sira in range(
        baglantilar.count()
    ):
        baglanti = baglantilar.nth(sira)

        try:
            href = temizle(
                baglanti.get_attribute(
                    "href"
                )
            )

            kart_metni = temizle(
                baglanti.inner_text(
                    timeout=2000
                )
            )

        except Exception:
            continue

        ilan_numarasi = ilan_numarasi_bul(
            href
        )

        if not ilan_numarasi:
            continue

        if ilan_numarasi in gorulenler:
            continue

        sade_kart = sade_metin(
            kart_metni
        )

        if (
            sade_metin(HEDEF_SEHIR)
            not in sade_kart
        ):
            continue

        if "pazarlik" in sade_kart:
            continue

        asama_eslesmesi = re.search(
            r"([12])\.\s*İhale\s*Tarihi",
            kart_metni,
            flags=re.IGNORECASE,
        )

        if (
            asama_eslesmesi is None
            or asama_eslesmesi.group(1)
            != HEDEF_ASAMA
        ):
            continue

        kategori = kategori_bilgisi_bul(
            kart_metni
        )

        if kategori is None:
            continue

        tarih_eslesmesi = re.search(
            r"1\.\s*İhale\s*Tarihi"
            r"\s*:?\s*"
            r"(\d{1,2}\.\d{1,2}\.\d{4}"
            r"(?:\s+\d{1,2}:\d{2})?)",
            kart_metni,
            flags=re.IGNORECASE,
        )

        bedel_eslesmesi = re.search(
            r"(?:Satışa\s+Esas\s+Bedel"
            r"|Satış\s+Bedeli)"
            r"\s*:?\s*₺?\s*"
            r"([\d.]+,\d{2})",
            kart_metni,
            flags=re.IGNORECASE,
        )

        gorulenler.add(
            ilan_numarasi
        )

        ilanlar.append(
            {
                "ilan_numarasi": ilan_numarasi,
                "sehir": "Edirne",
                "ihale_asamasi": "1",
                "liste_ihale_tarihi": (
                    temizle(
                        tarih_eslesmesi.group(1)
                    )
                    if tarih_eslesmesi
                    else None
                ),
                "bedel_metni": (
                    bedel_eslesmesi.group(1)
                    + " TL"
                    if bedel_eslesmesi
                    else None
                ),
                "kart_metni": kart_metni,
                "adres": urljoin(
                    BASE_URL,
                    href,
                ),
                **kategori,
            }
        )

    return ilanlar


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print("GİB EDİRNE 1. İHALE KISA TESTİ")
    print("=" * 72)
    print(
        "Sıra: İl → 1. İhale → Ara"
    )
    print(
        "Yalnızca ilk sonuç sayfası okunacak."
    )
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

            sayfa.wait_for_timeout(7000)

            print(
                "Başlangıç filtreleri:",
                " | ".join(
                    combobox_metinlerini_oku(
                        sayfa
                    )
                ),
            )

            print()
            print("1. Edirne seçiliyor...")
            il_sec(sayfa)

            print()
            print("2. 1. İhale seçiliyor...")
            ihale_turu_sec(sayfa)

            print()
            print("3. Ara düğmesine basılıyor...")
            ara_butonuna_bas(sayfa)

            ilanlar = (
                ilk_sayfadaki_ilanlari_oku(
                    sayfa
                )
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
                "sehir": "Edirne",
                "ihale_turu": "1. İhale",
                "ilan_sayisi": len(
                    ilanlar
                ),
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
            print("KISA TEST SONUCU")
            print("=" * 72)
            print(
                f"Edirne 1. ihale hedef ilanı: "
                f"{len(ilanlar)}"
            )

            for ilan in ilanlar[:10]:
                print()
                print(
                    f"İlan: "
                    f"{ilan['ilan_numarasi']}"
                )
                print(
                    f"Kategori: "
                    f"{ilan['kategori_adi']}"
                )
                print(
                    f"Tarih: "
                    f"{ilan['liste_ihale_tarihi']}"
                )
                print(
                    f"Bedel: "
                    f"{ilan['bedel_metni']}"
                )
                print(
                    f"Adres: "
                    f"{ilan['adres']}"
                )
                print(
                    f"Kart: "
                    f"{ilan['kart_metni'][:250]}"
                )

            print()
            print(f"JSON: {JSON_DOSYASI}")
            print(f"HTML: {HTML_DOSYASI}")
            print(
                f"Ekran: {EKRAN_GORUNTUSU}"
            )

            input(
                "\nTarayıcıyı kapatmak için "
                "Enter'a bas..."
            )

        except Exception as hata:
            print()
            print(
                f"TEST HATASI: {hata}"
            )

            try:
                sayfa.screenshot(
                    path=str(
                        EKRAN_GORUNTUSU
                    ),
                    full_page=True,
                )

                HTML_DOSYASI.write_text(
                    sayfa.content(),
                    encoding="utf-8",
                )

            except Exception:
                pass

        finally:
            tarayici.close()


if __name__ == "__main__":
    main()