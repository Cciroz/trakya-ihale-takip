import json
import re
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)
from playwright.sync_api import sync_playwright


BASE_URL = "https://www.ilan.gov.tr"

VASITA_URL = (
    "https://www.ilan.gov.tr/"
    "ilan/kategori/2/vasita?ats=2"
)

HEDEF_SEHIR = "Tekirdağ"

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tekirdag_otomobil.html"
)

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tekirdag_otomobil.json"
)

EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "ilan_gov_tekirdag_otomobil.png"
)

HATA_HTML_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tekirdag_hata.html"
)

HATA_EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "ilan_gov_tekirdag_hata.png"
)


def temizle(metin):
    """
    Metindeki gereksiz boşlukları temizler.
    """

    if metin is None:
        return ""

    return " ".join(
        str(metin).replace("\xa0", " ").split()
    ).strip()


def hata_kaydet(sayfa, mesaj):
    """
    Hata anındaki ekran görüntüsünü ve HTML kodunu kaydeder.
    """

    print()
    print("=" * 72)
    print(f"HATA: {mesaj}")
    print("=" * 72)

    try:
        sayfa.screenshot(
            path=str(HATA_EKRAN_GORUNTUSU),
            full_page=True,
        )

        print(
            "Hata ekran görüntüsü:"
        )
        print(HATA_EKRAN_GORUNTUSU)

    except Exception as hata:
        print(
            "Hata ekran görüntüsü kaydedilemedi:"
        )
        print(hata)

    try:
        HATA_HTML_DOSYASI.write_text(
            sayfa.content(),
            encoding="utf-8",
        )

        print("Hata HTML dosyası:")
        print(HATA_HTML_DOSYASI)

    except Exception as hata:
        print(
            "Hata HTML dosyası kaydedilemedi:"
        )
        print(hata)


def sayfayi_ac(
    sayfa,
    adres,
    aciklama,
):
    """
    Verilen adresi açar ve JavaScript'in yüklenmesini bekler.
    """

    print()
    print(f"{aciklama} açılıyor...")
    print(f"Adres: {adres}")

    cevap = sayfa.goto(
        adres,
        wait_until="domcontentloaded",
        timeout=60000,
    )

    if cevap is not None:
        print(
            f"{aciklama} HTTP kodu: "
            f"{cevap.status}"
        )

    sayfa.wait_for_timeout(10000)

    print(
        f"{aciklama} son adres: "
        f"{sayfa.url}"
    )


def otomobil_baglantisini_bul(sayfa):
    """
    Vasıta sayfasındaki Otomobil bağlantısını bulur.
    """

    baglantilar = sayfa.locator(
        "a[href*='/ilan/kategori/']"
    )

    for sira in range(
        baglantilar.count()
    ):
        baglanti = baglantilar.nth(sira)

        try:
            metin = temizle(
                baglanti.inner_text(
                    timeout=2000
                )
            )

            href = temizle(
                baglanti.get_attribute(
                    "href"
                )
            )

        except Exception:
            continue

        if not href:
            continue

        metin_kucuk = metin.casefold()
        href_kucuk = href.casefold()

        if (
            metin_kucuk == "otomobil"
            or metin_kucuk.startswith(
                "otomobil ("
            )
            or "/otomobil" in href_kucuk
        ):
            return {
                "metin": metin,
                "adres": urljoin(
                    BASE_URL,
                    href,
                ),
            }

    return None


def ilan_ara_panelini_ac(sayfa):
    """
    Sayfanın üstündeki İlan Ara düğmesine basarak
    filtre panelini açar.
    """

    print()
    print("Filtre paneli açılıyor...")

    adaylar = sayfa.locator(
        "button.search-button:visible, "
        "a.search-button:visible"
    )

    print(
        "Üst İlan Ara düğmesi adayı:",
        adaylar.count(),
    )

    for sira in range(
        adaylar.count()
    ):
        aday = adaylar.nth(sira)

        try:
            if not aday.is_visible():
                continue

            bilgi = aday.evaluate(
                """
                element => ({
                    tag: element.tagName,
                    text: element.innerText,
                    className: element.className
                })
                """
            )

            print(
                "Üst İlan Ara düğmesi:",
                bilgi,
            )

            aday.scroll_into_view_if_needed()

            aday.click(
                timeout=15000,
                force=True,
            )

            sayfa.wait_for_timeout(5000)

            return True

        except Exception as hata:
            print(
                "Üst İlan Ara düğmesine "
                "basılırken hata:"
            )
            print(hata)

    return False


def ilan_yeri_kutusunu_bul(sayfa):
    """
    Başlığında 'İlan Yeri' yazan filtre kutusunu bulur.
    """

    kutular = sayfa.locator(
        ".list-detail-sidebar-box"
    )

    for sira in range(
        kutular.count()
    ):
        kutu = kutular.nth(sira)

        try:
            if not kutu.is_visible():
                continue

            baslik = kutu.locator(
                "h4"
            ).first

            if baslik.count() == 0:
                continue

            baslik_metni = temizle(
                baslik.inner_text(
                    timeout=2000
                )
            )

            if (
                baslik_metni.casefold()
                == "İlan Yeri".casefold()
            ):
                return kutu

        except Exception:
            continue

    return None


def ilan_yeri_listesini_ac(sayfa):
    """
    İlan Yeri bölümündeki şehir listesini açar.
    """

    print()
    print(
        "İlan Yeri şehir seçicisi aranıyor..."
    )

    ilan_yeri_kutusu = ilan_yeri_kutusunu_bul(
        sayfa
    )

    if ilan_yeri_kutusu is None:
        print(
            "İlan Yeri filtre kutusu bulunamadı."
        )
        return False

    print(
        "İlan Yeri filtre kutusu bulundu."
    )

    sehir_bileseni = ilan_yeri_kutusu.locator(
        "igt-fe-dropdown-async-address"
    )

    if (
        sehir_bileseni.count() == 0
        or not sehir_bileseni.first.is_visible()
    ):
        print(
            "İlan Yeri bölümü kapalı."
        )

        baslik_alani = ilan_yeri_kutusu.locator(
            ".list-detail-sidebar-title-container"
        ).first

        if baslik_alani.count() == 0:
            print(
                "İlan Yeri başlık alanı "
                "bulunamadı."
            )
            return False

        baslik_alani.click(
            timeout=10000,
            force=True,
        )

        sayfa.wait_for_timeout(3000)

    acilir_kutu = ilan_yeri_kutusu.locator(
        "igt-fe-dropdown-async-address "
        "ngx-select "
        ".ngx-select__toggle"
    ).first

    if acilir_kutu.count() == 0:
        print(
            "Lütfen İl Seçiniz alanı "
            "bulunamadı."
        )
        return False

    try:
        bilgi = acilir_kutu.evaluate(
            """
            element => ({
                tag: element.tagName,
                text: element.innerText,
                className: element.className
            })
            """
        )

        print(
            "Şehir seçicisi bulundu:",
            bilgi,
        )

        acilir_kutu.scroll_into_view_if_needed()

        acilir_kutu.click(
            timeout=10000,
            force=True,
        )

        sayfa.wait_for_timeout(4000)

        return True

    except Exception as hata:
        print(
            "Şehir listesi açılamadı:"
        )
        print(hata)

        return False


def sehir_secenegini_sec(
    sayfa,
    sehir,
):
    """
    Açılan şehir listesinden hedef şehri seçer.
    """

    print()
    print(
        f"{sehir} seçeneği aranıyor..."
    )

    sayfa.wait_for_timeout(2500)

    desen = re.compile(
        rf"^\s*{re.escape(sehir)}"
        rf"(?:\s*\(\d+\))?\s*$",
        re.IGNORECASE,
    )

    seciciler = [
        ".ngx-select__item",
        ".ngx-select__choices-row",
        ".ngx-select__choices li",
        ".dropdown-menu li",
        "[role='option']",
        "li",
    ]

    for secici in seciciler:
        adaylar = sayfa.locator(
            f"{secici}:visible"
        )

        for sira in range(
            adaylar.count()
        ):
            aday = adaylar.nth(sira)

            try:
                metin = temizle(
                    aday.inner_text(
                        timeout=2000
                    )
                )

                if not desen.fullmatch(
                    metin
                ):
                    continue

                bilgi = aday.evaluate(
                    """
                    element => ({
                        tag: element.tagName,
                        text: element.innerText,
                        className: element.className,
                        role:
                            element.getAttribute(
                                "role"
                            )
                    })
                    """
                )

                print(
                    f"{sehir} bulundu:",
                    bilgi,
                )

                aday.scroll_into_view_if_needed()

                aday.click(
                    timeout=10000,
                    force=True,
                )

                sayfa.wait_for_timeout(4000)

                return True

            except Exception:
                continue

    metin_adaylari = sayfa.get_by_text(
        desen
    )

    for sira in range(
        metin_adaylari.count()
    ):
        aday = metin_adaylari.nth(sira)

        try:
            if not aday.is_visible():
                continue

            metin = temizle(
                aday.inner_text(
                    timeout=2000
                )
            )

            if not desen.fullmatch(
                metin
            ):
                continue

            print(
                f"{sehir} tam metinle bulundu:",
                aday.evaluate(
                    """
                    element => ({
                        tag: element.tagName,
                        text: element.innerText,
                        className: element.className
                    })
                    """
                ),
            )

            aday.scroll_into_view_if_needed()

            aday.click(
                timeout=10000,
                force=True,
            )

            sayfa.wait_for_timeout(4000)

            return True

        except Exception:
            continue

    print(
        f"{sehir} şehir listesinde bulunamadı."
    )

    return False


def secili_sehri_oku(sayfa):
    """
    Şehir seçicisinde görünen seçili şehir metnini okur.
    """

    ilan_yeri_kutusu = ilan_yeri_kutusunu_bul(
        sayfa
    )

    if ilan_yeri_kutusu is None:
        return ""

    seciciler = [
        ".ngx-select__selected",
        ".ngx-select__selected-single",
        ".ngx-select__selected-plural",
        ".ngx-select__toggle",
    ]

    for secici in seciciler:
        alan = ilan_yeri_kutusu.locator(
            secici
        ).first

        if alan.count() == 0:
            continue

        try:
            metin = temizle(
                alan.inner_text(
                    timeout=2000
                )
            )

            if metin:
                return metin

        except Exception:
            continue

    return ""


def alttaki_ilan_ara_butonuna_bas(sayfa):
    """
    Filtre panelinin en altında bulunan İlan Ara düğmesine basar.
    """

    print()
    print(
        "Filtre panelinin altındaki "
        "İlan Ara düğmesi aranıyor..."
    )

    panel = sayfa.locator(
        ".list-detail-sidebar"
    ).first

    panel_butonlari = panel.locator(
        "button:visible"
    ).filter(
        has_text=re.compile(
            r"^\s*İlan Ara\s*$",
            re.IGNORECASE,
        )
    )

    print(
        "Panel içindeki İlan Ara düğmesi:",
        panel_butonlari.count(),
    )

    if panel_butonlari.count() > 0:
        hedef = panel_butonlari.last

    else:
        butonlar = sayfa.locator(
            "button:visible"
        ).filter(
            has_text=re.compile(
                r"^\s*İlan Ara\s*$",
                re.IGNORECASE,
            )
        )

        print(
            "Sayfadaki toplam görünür "
            "İlan Ara düğmesi:",
            butonlar.count(),
        )

        if butonlar.count() == 0:
            print(
                "Alttaki İlan Ara düğmesi "
                "bulunamadı."
            )
            return False

        hedef = butonlar.last

    try:
        bilgi = hedef.evaluate(
            """
            element => ({
                tag: element.tagName,
                text: element.innerText,
                id: element.id,
                className: element.className,
                type: element.getAttribute("type"),
                disabled: element.disabled,
                rect: element.getBoundingClientRect()
            })
            """
        )

        print(
            "Tıklanacak alt İlan Ara düğmesi:",
            bilgi,
        )

        hedef.scroll_into_view_if_needed()

        sayfa.wait_for_timeout(1500)

        hedef.click(
            timeout=15000,
            force=True,
        )

        print(
            "Alt İlan Ara düğmesine basıldı."
        )

        sayfa.wait_for_timeout(12000)

        return True

    except Exception as hata:
        print(
            "Alt İlan Ara düğmesine "
            "basılamadı:"
        )
        print(hata)

        return False


def ilan_numarasi_bul(adres):
    """
    İlan adresindeki numarayı bulur.
    """

    eslesme = re.search(
        r"/ilan/(\d+)(?:/|$)",
        adres,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def ilan_baglantilarini_oku(sayfa):
    """
    Sonuç sayfasındaki ilanları okur.
    """

    bulunanlar = []
    gorulen_numaralar = set()

    baglantilar = sayfa.locator(
        "a[href*='/ilan/']"
    )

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

        gorulen_numaralar.add(
            ilan_numarasi
        )

        try:
            baslik = temizle(
                baglanti.inner_text(
                    timeout=2000
                )
            )
        except Exception:
            baslik = ""

        try:
            yakin_metin = baglanti.evaluate(
                """
                element => {
                    const selectors = [
                        "article",
                        "tr",
                        ".card",
                        ".listing-item",
                        ".search-result",
                        "li"
                    ];

                    for (
                        const selector of selectors
                    ) {
                        const kart =
                            element.closest(
                                selector
                            );

                        if (kart) {
                            return kart.innerText;
                        }
                    }

                    return element.parentElement
                        ? element.parentElement.innerText
                        : element.innerText;
                }
                """
            )

            yakin_metin = temizle(
                yakin_metin
            )

        except Exception:
            yakin_metin = baslik

        bulunanlar.append(
            {
                "ilan_numarasi": ilan_numarasi,
                "baslik": baslik,
                "yakin_metin": yakin_metin,
                "adres": tam_adres,
            }
        )

    return bulunanlar


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print(
        "ilan.gov.tr TEKİRDAĞ OTOMOBİL "
        "FİLTRE TESTİ"
    )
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
            sayfayi_ac(
                sayfa,
                VASITA_URL,
                "Vasıta sayfası",
            )

            print()
            print(
                "Otomobil bağlantısı aranıyor..."
            )

            otomobil = (
                otomobil_baglantisini_bul(
                    sayfa
                )
            )

            if otomobil is None:
                hata_kaydet(
                    sayfa,
                    "Otomobil bağlantısı "
                    "bulunamadı.",
                )
                raise SystemExit(1)

            print(
                "Otomobil bağlantısı bulundu:",
                otomobil,
            )

            sayfayi_ac(
                sayfa,
                otomobil["adres"],
                "Otomobil sayfası",
            )

            if not ilan_ara_panelini_ac(
                sayfa
            ):
                hata_kaydet(
                    sayfa,
                    "İlan Ara paneli açılamadı.",
                )
                raise SystemExit(1)

            if not ilan_yeri_listesini_ac(
                sayfa
            ):
                hata_kaydet(
                    sayfa,
                    "İlan Yeri şehir listesi "
                    "açılamadı.",
                )
                raise SystemExit(1)

            if not sehir_secenegini_sec(
                sayfa,
                HEDEF_SEHIR,
            ):
                hata_kaydet(
                    sayfa,
                    f"{HEDEF_SEHIR} seçilemedi.",
                )
                raise SystemExit(1)

            secili_sehir = secili_sehri_oku(
                sayfa
            )

            print()
            print(
                "Filtrede görünen seçili şehir:",
                secili_sehir,
            )

            if (
                HEDEF_SEHIR.casefold()
                not in secili_sehir.casefold()
            ):
                hata_kaydet(
                    sayfa,
                    "Şehir seçimi doğrulanamadı. "
                    f"Beklenen: {HEDEF_SEHIR}. "
                    f"Görünen: {secili_sehir}",
                )
                raise SystemExit(1)

            if not alttaki_ilan_ara_butonuna_bas(
                sayfa
            ):
                hata_kaydet(
                    sayfa,
                    "Filtre panelinin altındaki "
                    "İlan Ara düğmesine "
                    "basılamadı.",
                )
                raise SystemExit(1)

            print()
            print(
                "Filtre sonrası adres:",
                sayfa.url,
            )

            try:
                sayfa.wait_for_load_state(
                    "networkidle",
                    timeout=30000,
                )
            except PlaywrightTimeoutError:
                print(
                    "Ağ tamamen durmadı. "
                    "Mevcut sonuçlarla "
                    "devam ediliyor."
                )

            sayfa.wait_for_timeout(6000)

            html = sayfa.content()

            HTML_DOSYASI.write_text(
                html,
                encoding="utf-8",
            )

            sayfa.screenshot(
                path=str(EKRAN_GORUNTUSU),
                full_page=True,
            )

            ilanlar = ilan_baglantilarini_oku(
                sayfa
            )

            sonuc = {
                "son_adres": sayfa.url,
                "kategori": "Vasıta",
                "alt_kategori": "Otomobil",
                "sehir": HEDEF_SEHIR,
                "secili_sehir_metni": (
                    secili_sehir
                ),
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
            print("TEST SONUCU")
            print("=" * 72)
            print(
                f"Son adres: {sayfa.url}"
            )
            print(
                f"Seçili şehir: "
                f"{secili_sehir}"
            )
            print(
                f"Bulunan {HEDEF_SEHIR} "
                "otomobil ilanı: "
                f"{len(ilanlar)}"
            )

            for ilan in ilanlar[:10]:
                print()
                print(
                    "İlan no: "
                    f"{ilan['ilan_numarasi']}"
                )
                print(
                    "Başlık: "
                    f"{ilan['baslik']}"
                )
                print(
                    "Adres: "
                    f"{ilan['adres']}"
                )
                print(
                    "Yakın metin: "
                    f"{ilan['yakin_metin'][:300]}"
                )

            print()
            print(
                f"HTML: {HTML_DOSYASI}"
            )
            print(
                f"Ekran görüntüsü: "
                f"{EKRAN_GORUNTUSU}"
            )
            print(
                f"JSON: {JSON_DOSYASI}"
            )

            input(
                "\nSonuç ekranını kontrol et. "
                "Tarayıcıyı kapatmak için "
                "Enter'a bas..."
            )

        finally:
            tarayici.close()


if __name__ == "__main__":
    main()