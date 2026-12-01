import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright


BASE_URL = "https://ilan.gib.gov.tr/"

HEDEF_SEHIRLER = [
    "Edirne",
    "Kırklareli",
    "Tekirdağ",
    "Çanakkale",
    "Balıkesir",
]

IHALE_TURLERI = [
    {
        "secenek": "1. İhale",
        "asama": "1",
    },
    {
        "secenek": "2. İhale",
        "asama": "2",
    },
]

PROJE_KLASORU = (
    Path(__file__).resolve().parent.parent
)

CIKTI_KLASORU = (
    PROJE_KLASORU
    / "test_outputs"
)

CIKTI_DOSYASI = (
    CIKTI_KLASORU
    / "gib_filtreli_bes_sehir_liste.json"
)

HATA_KLASORU = (
    CIKTI_KLASORU
    / "gib_filtre_hatalari"
)

SONUC_BEKLEME_MS = 5000
FORM_YENILENME_BEKLEMESI_MS = 2500
SAYFA_BEKLEME_MS = 3500
MAKSIMUM_SAYFA = 100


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


def turkce_buyuk(metin):
    metin = temizle(metin)

    metin = metin.translate(
        str.maketrans(
            {
                "i": "İ",
                "ı": "I",
            }
        )
    )

    return metin.upper()


def ilan_numarasi_bul(adres):
    eslesme = re.search(
        r"[?&]ilanId=(\d+)",
        adres,
        flags=re.IGNORECASE,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def hata_kaydet(
    sayfa,
    dosya_adi,
):
    HATA_KLASORU.mkdir(
        exist_ok=True
    )

    guvenli_ad = re.sub(
        r"[^a-zA-Z0-9_-]+",
        "_",
        sade_metin(dosya_adi),
    )

    try:
        (
            HATA_KLASORU
            / f"{guvenli_ad}.html"
        ).write_text(
            sayfa.content(),
            encoding="utf-8",
        )
    except Exception:
        pass

    try:
        sayfa.screenshot(
            path=str(
                HATA_KLASORU
                / f"{guvenli_ad}.png"
            ),
            full_page=True,
        )
    except Exception:
        pass


def ana_sayfayi_ac(sayfa):
    cevap = sayfa.goto(
        BASE_URL,
        wait_until="domcontentloaded",
        timeout=60000,
    )

    if (
        cevap is not None
        and cevap.status >= 400
    ):
        raise RuntimeError(
            f"GİB HTTP {cevap.status}"
        )

    sayfa.wait_for_timeout(6000)


def filtre_formunu_bul(sayfa):
    """
    Dört görünür combobox ve submit düğmesi
    barındıran gerçek filtre formunu bulur.
    """

    formlar = sayfa.locator(
        "form:visible"
    )

    for sira in range(
        formlar.count()
    ):
        form = formlar.nth(sira)

        try:
            combobox_sayisi = (
                form.get_by_role(
                    "combobox"
                ).count()
            )

            submit_sayisi = (
                form.locator(
                    "button[type='submit']"
                ).count()
            )

            if (
                combobox_sayisi >= 4
                and submit_sayisi >= 1
            ):
                return form

        except Exception:
            continue

    # Form etiketi yoksa görünür İl Seçiniz
    # kutusundan uygun ortak üst bölümü bul.
    il_kutulari = sayfa.get_by_role(
        "combobox"
    )

    for sira in range(
        il_kutulari.count()
    ):
        il_kutusu = il_kutulari.nth(
            sira
        )

        try:
            if not il_kutusu.is_visible():
                continue

            metin = temizle(
                il_kutusu.inner_text(
                    timeout=2000
                )
            )

            if "il seçiniz" not in (
                metin.casefold()
            ):
                continue

            panel = il_kutusu.locator(
                "xpath=ancestor::*["
                ".//*[@role='combobox' and "
                "contains(normalize-space(.), "
                "'Tür Seçiniz')]"
                "and "
                ".//button[@type='submit']"
                "][1]"
            )

            if panel.count() > 0:
                return panel.first

        except Exception:
            continue

    return None


def form_comboboxlarini_oku(form):
    """
    Görünür filtre formundaki combobox metinlerini
    sırasıyla döndürür.
    """

    kutular = form.get_by_role(
        "combobox"
    )

    sonuclar = []

    for sira in range(
        kutular.count()
    ):
        kutu = kutular.nth(sira)

        try:
            if not kutu.is_visible():
                continue

            sonuclar.append(
                temizle(
                    kutu.inner_text(
                        timeout=2000
                    )
                )
            )

        except Exception:
            continue

    return sonuclar


def form_combobox_bul(
    form,
    metin,
):
    kutular = form.get_by_role(
        "combobox"
    )

    for sira in range(
        kutular.count()
    ):
        kutu = kutular.nth(sira)

        try:
            if not kutu.is_visible():
                continue

            kutu_metni = temizle(
                kutu.inner_text(
                    timeout=2000
                )
            )

            if (
                sade_metin(metin)
                in sade_metin(kutu_metni)
            ):
                return kutu

        except Exception:
            continue

    return None


def acik_listeden_sec(
    sayfa,
    secenek_metni,
):
    beklenen = sade_metin(
        secenek_metni
    )

    adaylar = sayfa.locator(
        "[role='option']:visible, "
        "li:visible"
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
        f"Seçenek bulunamadı: "
        f"{secenek_metni}. "
        f"Görünen seçenekler: "
        f"{gorunenler}"
    )


def il_sec(
    sayfa,
    sehir,
):
    form = filtre_formunu_bul(
        sayfa
    )

    if form is None:
        raise RuntimeError(
            "Filtre formu bulunamadı."
        )

    il_kutusu = form_combobox_bul(
        form,
        "İl Seçiniz",
    )

    if il_kutusu is None:
        raise RuntimeError(
            "İl Seçiniz kutusu bulunamadı."
        )

    il_kutusu.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(700)

    acik_listeden_sec(
        sayfa,
        turkce_buyuk(sehir),
    )

    # İl seçilince GİB ilçe alanını yükleyerek
    # filtre formunu yeniden oluşturabiliyor.
    sayfa.wait_for_timeout(
        FORM_YENILENME_BEKLEMESI_MS
    )

    # Yeni oluşturulan formu yeniden bul.
    form = filtre_formunu_bul(
        sayfa
    )

    if form is None:
        raise RuntimeError(
            "İl seçiminden sonra filtre formu "
            "yeniden bulunamadı."
        )

    metinler = form_comboboxlarini_oku(
        form
    )

    print(
        "İl seçiminden sonraki filtreler:",
        " | ".join(metinler),
    )

    if not any(
        sade_metin(sehir)
        in sade_metin(metin)
        for metin in metinler
    ):
        raise RuntimeError(
            f"İl seçimi uygulanmadı: "
            f"{sehir}"
        )


def ihale_turu_sec(
    sayfa,
    ihale_turu,
):
    # İl seçiminden sonra form yeniden oluştuğu için
    # formu tekrar buluyoruz.
    form = filtre_formunu_bul(
        sayfa
    )

    if form is None:
        raise RuntimeError(
            "İhale türü için filtre formu "
            "bulunamadı."
        )

    tur_kutusu = form_combobox_bul(
        form,
        "Tür Seçiniz",
    )

    if tur_kutusu is None:
        raise RuntimeError(
            "Tür Seçiniz kutusu bulunamadı."
        )

    tur_kutusu.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(700)

    acik_listeden_sec(
        sayfa,
        ihale_turu,
    )

    sayfa.wait_for_timeout(1200)

    # Tür seçimi de React yeniden çizimine neden olabilir.
    form = filtre_formunu_bul(
        sayfa
    )

    if form is None:
        raise RuntimeError(
            "İhale türü seçiminden sonra filtre "
            "formu bulunamadı."
        )

    metinler = form_comboboxlarini_oku(
        form
    )

    print(
        "İhale türünden sonraki filtreler:",
        " | ".join(metinler),
    )

    if not any(
        sade_metin(ihale_turu)
        in sade_metin(metin)
        for metin in metinler
    ):
        raise RuntimeError(
            "İhale türü seçimi uygulanmadı: "
            f"{ihale_turu}"
        )


def filtreleri_dogrula(
    sayfa,
    sehir,
    ihale_turu,
):
    form = filtre_formunu_bul(
        sayfa
    )

    if form is None:
        raise RuntimeError(
            "Filtre doğrulama formu bulunamadı."
        )

    metinler = form_comboboxlarini_oku(
        form
    )

    print(
        "Ara öncesi filtreler:",
        " | ".join(metinler),
    )

    sehir_var = any(
        sade_metin(sehir)
        in sade_metin(metin)
        for metin in metinler
    )

    ihale_var = any(
        sade_metin(ihale_turu)
        in sade_metin(metin)
        for metin in metinler
    )

    if not sehir_var:
        raise RuntimeError(
            f"Ara öncesinde şehir seçili değil: "
            f"{sehir}"
        )

    if not ihale_var:
        raise RuntimeError(
            "Ara öncesinde ihale türü seçili değil: "
            f"{ihale_turu}"
        )

    return form


def ara_butonuna_bas(
    sayfa,
    form,
):
    butonlar = form.locator(
        "button[type='submit']:visible"
    )

    if butonlar.count() == 0:
        raise RuntimeError(
            "Filtre formundaki Ara düğmesi "
            "bulunamadı."
        )

    buton = butonlar.last

    print(
        "Ara düğmesi:",
        buton.evaluate(
            """
            element => ({
                type:
                    element.getAttribute("type"),
                text:
                    element.innerText || "",
                ariaLabel:
                    element.getAttribute(
                        "aria-label"
                    ) || "",
                title:
                    element.getAttribute(
                        "title"
                    ) || ""
            })
            """
        ),
    )

    buton.scroll_into_view_if_needed()

    buton.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(
        SONUC_BEKLEME_MS
    )


def kategori_bilgisi_bul(
    kart_metni,
):
    metin = sade_metin(
        kart_metni
    )

    if "arac" in metin:
        return {
            "kategori": "arac",
            "kategori_adi": "Araç",
            "ikon": "🚗",
            "kaynak_kategorisi": (
                "Araç"
            ),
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
            "kategori_adi": (
                "Arsa ve Arazi"
            ),
            "ikon": "🌳",
            "kaynak_kategorisi": (
                "Arsa-Arazi"
            ),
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
            "kategori_adi": (
                "Konut ve İşyeri"
            ),
            "ikon": "🏠",
            "kaynak_kategorisi": (
                "Konut-İşyeri"
            ),
        }

    return None


def sayfadaki_ilanlari_oku(
    sayfa,
    sehir,
    asama,
):
    bulunanlar = []
    gorulenler = set()

    baglantilar = sayfa.locator(
        "a[href*='ilanId=']"
    )

    print(
        "Sayfadaki ham ilan bağlantısı:",
        baglantilar.count(),
    )

    for sira in range(
        baglantilar.count()
    ):
        baglanti = baglantilar.nth(
            sira
        )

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
            sade_metin(sehir)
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
            != asama
        ):
            continue

        kategori = kategori_bilgisi_bul(
            kart_metni
        )

        if kategori is None:
            continue

        tarih_eslesmesi = re.search(
            rf"{asama}\.\s*İhale\s*Tarihi"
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

        bulunanlar.append(
            {
                "ilan_numarasi": (
                    ilan_numarasi
                ),
                "sehir": sehir,
                "ihale_asamasi": asama,
                "liste_ihale_tarihi": (
                    temizle(
                        tarih_eslesmesi.group(
                            1
                        )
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
                "kart_metni": (
                    kart_metni
                ),
                "adres": urljoin(
                    BASE_URL,
                    href,
                ),
                **kategori,
            }
        )

    return bulunanlar


def sonraki_sayfaya_gec(sayfa):
    dugmeler = sayfa.locator(
        "button.MuiPaginationItem-previousNext"
    )

    if dugmeler.count() == 0:
        return False

    ileri = dugmeler.last

    try:
        if ileri.is_disabled():
            return False
    except Exception:
        pass

    class_metni = temizle(
        ileri.get_attribute(
            "class"
        )
    )

    if "Mui-disabled" in class_metni:
        return False

    ileri.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(
        SAYFA_BEKLEME_MS
    )

    return True


def filtreyi_tara(
    sayfa,
    sehir,
    ihale_bilgisi,
):
    ana_sayfayi_ac(
        sayfa
    )

    print(
        f"İl seçiliyor: {sehir}"
    )

    il_sec(
        sayfa,
        sehir,
    )

    print(
        "İhale türü seçiliyor: "
        f"{ihale_bilgisi['secenek']}"
    )

    ihale_turu_sec(
        sayfa,
        ihale_bilgisi["secenek"],
    )

    form = filtreleri_dogrula(
        sayfa,
        sehir,
        ihale_bilgisi["secenek"],
    )

    print(
        "Ara düğmesine basılıyor..."
    )

    ara_butonuna_bas(
        sayfa,
        form,
    )

    tum_ilanlar = []
    gorulenler = set()

    for sayfa_no in range(
        1,
        MAKSIMUM_SAYFA + 1,
    ):
        sayfa_ilanlari = (
            sayfadaki_ilanlari_oku(
                sayfa,
                sehir,
                ihale_bilgisi["asama"],
            )
        )

        yeni_sayi = 0

        for ilan in sayfa_ilanlari:
            numara = ilan[
                "ilan_numarasi"
            ]

            if numara in gorulenler:
                continue

            gorulenler.add(
                numara
            )

            tum_ilanlar.append(
                ilan
            )

            yeni_sayi += 1

        print(
            f"{sehir} | "
            f"{ihale_bilgisi['secenek']} | "
            f"Sayfa {sayfa_no} | "
            f"Yeni ilan: {yeni_sayi}"
        )

        if not sonraki_sayfaya_gec(
            sayfa
        ):
            break

        time.sleep(0.5)

    return tum_ilanlar


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print(
        "GİB DOĞRU SIRALI FİLTRELİ "
        "LİSTE TARAMASI"
    )
    print("=" * 72)
    print(
        "Her sorguda form yeniden bulunacak."
    )
    print(
        "Sıra: İl → form yenilenmesi → "
        "İhale Türü → Ara"
    )
    print(
        "Pazarlık, Menkul ve Gemi alınmayacak."
    )

    tum_ilanlar = []
    hatalar = []

    with sync_playwright() as playwright:
        tarayici = (
            playwright.chromium.launch(
                headless=False,
            )
        )

        baglam = tarayici.new_context(
            locale="tr-TR",
            timezone_id=(
                "Europe/Istanbul"
            ),
            viewport={
                "width": 1440,
                "height": 1000,
            },
        )

        sayfa = baglam.new_page()

        try:
            for sehir in HEDEF_SEHIRLER:
                for ihale_bilgisi in (
                    IHALE_TURLERI
                ):
                    print()
                    print("=" * 72)
                    print(
                        f"{turkce_buyuk(sehir)} | "
                        f"{turkce_buyuk(ihale_bilgisi['secenek'])}"
                    )
                    print("=" * 72)

                    try:
                        bulunanlar = (
                            filtreyi_tara(
                                sayfa,
                                sehir,
                                ihale_bilgisi,
                            )
                        )

                        tum_ilanlar.extend(
                            bulunanlar
                        )

                        print(
                            "Filtre toplamı:",
                            len(bulunanlar),
                        )

                    except Exception as hata:
                        print(
                            f"HATA: {hata}"
                        )

                        hatalar.append(
                            {
                                "sehir": sehir,
                                "ihale_turu": (
                                    ihale_bilgisi[
                                        "secenek"
                                    ]
                                ),
                                "hata": str(hata),
                            }
                        )

                        hata_kaydet(
                            sayfa,
                            f"{sehir}_"
                            f"{ihale_bilgisi['asama']}",
                        )

                    time.sleep(1)

        finally:
            tarayici.close()

    benzersiz = {}

    for ilan in tum_ilanlar:
        anahtar = (
            ilan["ilan_numarasi"],
            ilan["ihale_asamasi"],
        )

        if anahtar not in benzersiz:
            benzersiz[
                anahtar
            ] = ilan

    ilanlar = list(
        benzersiz.values()
    )

    sonuc = {
        "tarama_zamani": (
            datetime.now().isoformat()
        ),
        "hedef_sehirler": (
            HEDEF_SEHIRLER
        ),
        "pazarlik_haric": True,
        "ilan_sayisi": len(
            ilanlar
        ),
        "hata_sayisi": len(
            hatalar
        ),
        "hatalar": hatalar,
        "ilanlar": ilanlar,
    }

    CIKTI_DOSYASI.write_text(
        json.dumps(
            sonuc,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 72)
    print("FİLTRELİ LİSTE SONUCU")
    print("=" * 72)
    print(
        f"Hedef ilan: {len(ilanlar)}"
    )
    print(
        f"Hata: {len(hatalar)}"
    )
    print(
        f"Sonuç: {CIKTI_DOSYASI}"
    )


if __name__ == "__main__":
    main()