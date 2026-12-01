import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)
from playwright.sync_api import sync_playwright


PROJE_KLASORU = Path(__file__).resolve().parent.parent

if str(PROJE_KLASORU) not in sys.path:
    sys.path.insert(
        0,
        str(PROJE_KLASORU),
    )


from app import app
from models import db
from sources.ilan_gov_detail_test import (
    detay_bilgilerini_oku,
)
from sources.ilan_gov_import import (
    ilani_ekle_veya_guncelle,
)


BASE_URL = "https://www.ilan.gov.tr"

VASITA_URL = (
    "https://www.ilan.gov.tr/"
    "ilan/kategori/2/vasita?ats=2"
)

HEDEF_SEHIRLER = [
    "Edirne",
    "Kırklareli",
    "Tekirdağ",
    "Çanakkale",
    "Balıkesir",
]

CIKTI_KLASORU = (
    PROJE_KLASORU
    / "test_outputs"
)

RAPOR_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_son_guncelleme.json"
)

HAM_ILAN_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_bes_sehir_otomobil.json"
)

DETAYLI_ILAN_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_bes_sehir_detaylari.json"
)

HATA_KLASORU = (
    CIKTI_KLASORU
    / "ilan_gov_update_hatalari"
)

SEHIRLER_ARASI_BEKLEME = 3
DETAYLAR_ARASI_BEKLEME = 1


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin)
        .replace("\xa0", " ")
        .split()
    ).strip()


def dosya_adi_anahtari(metin):
    metin = temizle(metin).casefold()

    metin = metin.translate(
        str.maketrans(
            {
                "ı": "i",
                "ş": "s",
                "ğ": "g",
                "ü": "u",
                "ö": "o",
                "ç": "c",
            }
        )
    )

    return re.sub(
        r"[^a-z0-9]+",
        "_",
        metin,
    ).strip("_")


def güvenli_bekle(
    sayfa,
    milisaniye,
):
    try:
        sayfa.wait_for_timeout(
            milisaniye
        )
    except Exception:
        pass


def sayfayi_ac(
    sayfa,
    adres,
    aciklama,
    bekleme=8000,
):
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

        if cevap.status >= 400:
            raise RuntimeError(
                f"{aciklama} HTTP "
                f"{cevap.status} döndürdü."
            )

    güvenli_bekle(
        sayfa,
        bekleme,
    )

    print(
        f"{aciklama} son adres: "
        f"{sayfa.url}"
    )


def erisim_engeli_var_mi(sayfa):
    try:
        metin = temizle(
            sayfa.locator(
                "body"
            ).inner_text(
                timeout=10000
            )
        ).casefold()

    except Exception:
        return None

    engel_ifadeleri = [
        "captcha",
        "robot olmadığınızı",
        "robot olmadiginizi",
        "access denied",
        "erişim engellendi",
        "erisim engellendi",
        "çok fazla istek",
        "too many requests",
    ]

    for ifade in engel_ifadeleri:
        if ifade in metin:
            return ifade

    return None


def otomobil_baglantisini_bul(sayfa):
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
            return urljoin(
                BASE_URL,
                href,
            )

    return None


def ilan_ara_panelini_ac(sayfa):
    adaylar = sayfa.locator(
        "button.search-button:visible, "
        "a.search-button:visible"
    )

    if adaylar.count() == 0:
        adaylar = sayfa.get_by_text(
            "İlan Ara",
            exact=True,
        )

    for sira in range(
        adaylar.count()
    ):
        aday = adaylar.nth(sira)

        try:
            if not aday.is_visible():
                continue

            aday.scroll_into_view_if_needed()

            aday.click(
                timeout=15000,
                force=True,
            )

            güvenli_bekle(
                sayfa,
                4000,
            )

            return True

        except Exception:
            continue

    return False


def ilan_yeri_kutusunu_bul(sayfa):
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
    ilan_yeri_kutusu = (
        ilan_yeri_kutusunu_bul(
            sayfa
        )
    )

    if ilan_yeri_kutusu is None:
        return False

    sehir_bileseni = ilan_yeri_kutusu.locator(
        "igt-fe-dropdown-async-address"
    )

    if (
        sehir_bileseni.count() == 0
        or not sehir_bileseni.first.is_visible()
    ):
        baslik_alani = ilan_yeri_kutusu.locator(
            ".list-detail-sidebar-title-container"
        ).first

        if baslik_alani.count() == 0:
            return False

        baslik_alani.click(
            timeout=10000,
            force=True,
        )

        güvenli_bekle(
            sayfa,
            2500,
        )

    acilir_kutu = ilan_yeri_kutusu.locator(
        "igt-fe-dropdown-async-address "
        "ngx-select "
        ".ngx-select__toggle"
    ).first

    if acilir_kutu.count() == 0:
        return False

    acilir_kutu.scroll_into_view_if_needed()

    acilir_kutu.click(
        timeout=10000,
        force=True,
    )

    güvenli_bekle(
        sayfa,
        3000,
    )

    return True


def sehri_sec(
    sayfa,
    sehir,
):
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

                aday.scroll_into_view_if_needed()

                aday.click(
                    timeout=10000,
                    force=True,
                )

                güvenli_bekle(
                    sayfa,
                    3000,
                )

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

            aday.click(
                timeout=10000,
                force=True,
            )

            güvenli_bekle(
                sayfa,
                3000,
            )

            return True

        except Exception:
            continue

    return False


def secili_sehri_oku(sayfa):
    kutu = ilan_yeri_kutusunu_bul(
        sayfa
    )

    if kutu is None:
        return ""

    seciciler = [
        ".ngx-select__selected",
        ".ngx-select__selected-single",
        ".ngx-select__selected-plural",
        ".ngx-select__toggle",
    ]

    for secici in seciciler:
        alan = kutu.locator(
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


def alttaki_ilan_ara_butonuna_bas(
    sayfa
):
    butonlar = sayfa.locator(
        "button:visible"
    ).filter(
        has_text=re.compile(
            r"^\s*İlan Ara\s*$",
            re.IGNORECASE,
        )
    )

    if butonlar.count() == 0:
        return False

    hedef = butonlar.last

    try:
        hedef.scroll_into_view_if_needed()

        güvenli_bekle(
            sayfa,
            1000,
        )

        hedef.click(
            timeout=15000,
            force=True,
        )

        güvenli_bekle(
            sayfa,
            10000,
        )

        return True

    except Exception:
        return False


def ilan_numarasi_bul(adres):
    eslesme = re.search(
        r"/ilan/(\d+)(?:/|$)",
        adres,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def ilanlari_oku(
    sayfa,
    sehir,
):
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
                        const selector
                        of selectors
                    ) {
                        const card =
                            element.closest(
                                selector
                            );

                        if (card) {
                            return card.innerText;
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
                "sehir": sehir,
                "kategori": "arac",
                "alt_kategori": "Otomobil",
            }
        )

    return bulunanlar


def hata_dosyasi_kaydet(
    sayfa,
    anahtar,
):
    HATA_KLASORU.mkdir(
        exist_ok=True
    )

    html_dosyasi = (
        HATA_KLASORU
        / f"{anahtar}.html"
    )

    ekran_dosyasi = (
        HATA_KLASORU
        / f"{anahtar}.png"
    )

    try:
        html_dosyasi.write_text(
            sayfa.content(),
            encoding="utf-8",
        )
    except Exception:
        pass

    try:
        sayfa.screenshot(
            path=str(ekran_dosyasi),
            full_page=True,
        )
    except Exception:
        pass


def tek_sehri_tara(
    sayfa,
    otomobil_url,
    sehir,
):
    print()
    print("=" * 72)
    print(
        f"{sehir} otomobil ilanları taranıyor"
    )
    print("=" * 72)

    sayfayi_ac(
        sayfa,
        otomobil_url,
        f"{sehir} otomobil sayfası",
        bekleme=6000,
    )

    engel = erisim_engeli_var_mi(
        sayfa
    )

    if engel:
        raise RuntimeError(
            f"Erişim kontrolü tespit edildi: "
            f"{engel}"
        )

    if not ilan_ara_panelini_ac(
        sayfa
    ):
        raise RuntimeError(
            "İlan Ara paneli açılamadı."
        )

    if not ilan_yeri_listesini_ac(
        sayfa
    ):
        raise RuntimeError(
            "İlan Yeri listesi açılamadı."
        )

    if not sehri_sec(
        sayfa,
        sehir,
    ):
        raise RuntimeError(
            f"{sehir} seçilemedi."
        )

    secili_sehir = secili_sehri_oku(
        sayfa
    )

    print(
        "Filtrede görünen şehir:",
        secili_sehir,
    )

    if (
        sehir.casefold()
        not in secili_sehir.casefold()
    ):
        raise RuntimeError(
            "Şehir seçimi doğrulanamadı. "
            f"Beklenen: {sehir}. "
            f"Görünen: {secili_sehir}"
        )

    if not alttaki_ilan_ara_butonuna_bas(
        sayfa
    ):
        raise RuntimeError(
            "Alttaki İlan Ara düğmesine "
            "basılamadı."
        )

    engel = erisim_engeli_var_mi(
        sayfa
    )

    if engel:
        raise RuntimeError(
            f"Erişim kontrolü tespit edildi: "
            f"{engel}"
        )

    ilanlar = ilanlari_oku(
        sayfa,
        sehir,
    )

    print(
        f"{sehir} için bulunan ilan: "
        f"{len(ilanlar)}"
    )

    return ilanlar


def detaylari_oku(
    sayfa,
    liste_ilanlari,
):
    detayli_ilanlar = []
    hatalar = []

    toplam = len(
        liste_ilanlari
    )

    print()
    print("=" * 72)
    print("İLAN DETAYLARI OKUNUYOR")
    print("=" * 72)
    print(
        f"Toplam detay: {toplam}"
    )

    for sira, liste_kaydi in enumerate(
        liste_ilanlari,
        start=1,
    ):
        ilan_numarasi = str(
            liste_kaydi.get(
                "ilan_numarasi",
                "",
            )
        )

        adres = liste_kaydi.get(
            "adres"
        )

        print()
        print(
            f"[{sira}/{toplam}] "
            f"{liste_kaydi.get('sehir')} | "
            f"İlan {ilan_numarasi}"
        )

        try:
            cevap = sayfa.goto(
                adres,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            if (
                cevap is not None
                and cevap.status >= 400
            ):
                raise RuntimeError(
                    f"HTTP {cevap.status}"
                )

            güvenli_bekle(
                sayfa,
                7000,
            )

            engel = erisim_engeli_var_mi(
                sayfa
            )

            if engel:
                raise RuntimeError(
                    "Erişim kontrolü: "
                    f"{engel}"
                )

            detay = detay_bilgilerini_oku(
                sayfa,
                liste_kaydi,
            )

            detay["sehir"] = (
                liste_kaydi["sehir"]
            )

            detay["kategori"] = "arac"
            detay["kategori_adi"] = "Araç"
            detay["alt_kategori"] = "Otomobil"
            detay["ikon"] = "🚗"

            detayli_ilanlar.append(
                detay
            )

            print(
                "Başlık: "
                f"{detay.get('baslik')}"
            )
            print(
                "Kurum: "
                f"{detay.get('kurum')}"
            )
            print(
                "Bedel: "
                f"{detay.get('muhammen_bedel_metni')}"
            )
            print(
                "1. ihale: "
                f"{detay.get('ilk_satis_tarihi')}"
            )
            print(
                "2. ihale: "
                f"{detay.get('ikinci_satis_tarihi')}"
            )

        except Exception as hata:
            hata_metni = str(
                hata
            )

            print(
                f"HATA: {hata_metni}"
            )

            hatalar.append(
                {
                    "ilan_numarasi": (
                        ilan_numarasi
                    ),
                    "sehir": (
                        liste_kaydi.get(
                            "sehir"
                        )
                    ),
                    "adres": adres,
                    "hata": hata_metni,
                }
            )

            hata_dosyasi_kaydet(
                sayfa,
                "detay_"
                + dosya_adi_anahtari(
                    ilan_numarasi
                ),
            )

        if sira < toplam:
            time.sleep(
                DETAYLAR_ARASI_BEKLEME
            )

    return detayli_ilanlar, hatalar


def veritabanini_guncelle(
    detayli_ilanlar,
):
    eklenen = 0
    guncellenen = 0
    degismeyen = 0
    hatalar = []

    with app.app_context():
        db.create_all()

        for kayit in detayli_ilanlar:
            ilan_numarasi = str(
                kayit.get(
                    "ilan_numarasi",
                    "",
                )
            )

            try:
                sonuc = (
                    ilani_ekle_veya_guncelle(
                        kayit
                    )
                )

                durum = sonuc[
                    "durum"
                ]

                if durum == "eklendi":
                    eklenen += 1

                elif durum == "guncellendi":
                    guncellenen += 1

                else:
                    degismeyen += 1

            except Exception as hata:
                hatalar.append(
                    {
                        "ilan_numarasi": (
                            ilan_numarasi
                        ),
                        "hata": str(hata),
                    }
                )

        if hatalar:
            db.session.rollback()

        else:
            db.session.commit()

    return {
        "basarili": not hatalar,
        "eklenen": eklenen if not hatalar else 0,
        "guncellenen": (
            guncellenen
            if not hatalar
            else 0
        ),
        "degismeyen": (
            degismeyen
            if not hatalar
            else 0
        ),
        "hatalar": hatalar,
    }


def main():
    baslangic = datetime.now()

    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print(
        "ilan.gov.tr BEŞ ŞEHİR "
        "OTOMOBİL GÜNCELLEMESİ"
    )
    print("=" * 72)
    print(
        f"Başlangıç: "
        f"{baslangic:%d.%m.%Y %H:%M:%S}"
    )

    tum_liste_ilanlari = []
    liste_hatalari = []
    detay_hatalari = []
    detayli_ilanlar = []
    aktarim_sonucu = None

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
                bekleme=8000,
            )

            otomobil_url = (
                otomobil_baglantisini_bul(
                    sayfa
                )
            )

            if not otomobil_url:
                raise RuntimeError(
                    "Otomobil bağlantısı "
                    "bulunamadı."
                )

            print(
                "Otomobil adresi:",
                otomobil_url,
            )

            for sehir in HEDEF_SEHIRLER:
                try:
                    sehir_ilanlari = (
                        tek_sehri_tara(
                            sayfa,
                            otomobil_url,
                            sehir,
                        )
                    )

                    tum_liste_ilanlari.extend(
                        sehir_ilanlari
                    )

                except Exception as hata:
                    print(
                        f"{sehir} tarama hatası: "
                        f"{hata}"
                    )

                    liste_hatalari.append(
                        {
                            "sehir": sehir,
                            "hata": str(hata),
                        }
                    )

                    hata_dosyasi_kaydet(
                        sayfa,
                        "liste_"
                        + dosya_adi_anahtari(
                            sehir
                        ),
                    )

                time.sleep(
                    SEHIRLER_ARASI_BEKLEME
                )

            # Aynı ilan farklı şehir sorgularından gelirse
            # tek kayda indir.
            benzersiz_ilanlar = {}

            for ilan in tum_liste_ilanlari:
                ilan_numarasi = ilan[
                    "ilan_numarasi"
                ]

                if (
                    ilan_numarasi
                    not in benzersiz_ilanlar
                ):
                    benzersiz_ilanlar[
                        ilan_numarasi
                    ] = ilan

            tum_liste_ilanlari = list(
                benzersiz_ilanlar.values()
            )

            HAM_ILAN_DOSYASI.write_text(
                json.dumps(
                    {
                        "tarama_zamani": (
                            datetime.now().isoformat()
                        ),
                        "hedef_sehirler": (
                            HEDEF_SEHIRLER
                        ),
                        "ilan_sayisi": len(
                            tum_liste_ilanlari
                        ),
                        "liste_hatalari": (
                            liste_hatalari
                        ),
                        "ilanlar": (
                            tum_liste_ilanlari
                        ),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            if liste_hatalari:
                print()
                print(
                    "En az bir şehir sorgusunda "
                    "hata bulundu."
                )
                print(
                    "Yanlış veya eksik aktarımı "
                    "önlemek için veritabanı "
                    "güncellenmeyecek."
                )

            else:
                (
                    detayli_ilanlar,
                    detay_hatalari,
                ) = detaylari_oku(
                    sayfa,
                    tum_liste_ilanlari,
                )

        finally:
            tarayici.close()

    DETAYLI_ILAN_DOSYASI.write_text(
        json.dumps(
            {
                "tarama_zamani": (
                    datetime.now().isoformat()
                ),
                "girdi_ilan_sayisi": len(
                    tum_liste_ilanlari
                ),
                "basarili_detay_sayisi": len(
                    detayli_ilanlar
                ),
                "hata_sayisi": len(
                    detay_hatalari
                ),
                "hatalar": detay_hatalari,
                "ilanlar": detayli_ilanlar,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if (
        not liste_hatalari
        and not detay_hatalari
    ):
        aktarim_sonucu = (
            veritabanini_guncelle(
                detayli_ilanlar
            )
        )

    bitis = datetime.now()

    rapor = {
        "baslangic_zamani": (
            baslangic.isoformat()
        ),
        "bitis_zamani": (
            bitis.isoformat()
        ),
        "sure_saniye": (
            bitis
            - baslangic
        ).total_seconds(),
        "hedef_sehirler": (
            HEDEF_SEHIRLER
        ),
        "kategori": "Otomobil",
        "liste_ilan_sayisi": len(
            tum_liste_ilanlari
        ),
        "detayli_ilan_sayisi": len(
            detayli_ilanlar
        ),
        "liste_hatalari": (
            liste_hatalari
        ),
        "detay_hatalari": (
            detay_hatalari
        ),
        "veritabani": (
            aktarim_sonucu
        ),
    }

    RAPOR_DOSYASI.write_text(
        json.dumps(
            rapor,
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 72)
    print("GÜNCELLEME SONUCU")
    print("=" * 72)
    print(
        f"Liste ilanı: "
        f"{len(tum_liste_ilanlari)}"
    )
    print(
        f"Detayı okunan: "
        f"{len(detayli_ilanlar)}"
    )
    print(
        f"Şehir hatası: "
        f"{len(liste_hatalari)}"
    )
    print(
        f"Detay hatası: "
        f"{len(detay_hatalari)}"
    )

    if aktarim_sonucu:
        print(
            f"Eklenen: "
            f"{aktarim_sonucu['eklenen']}"
        )
        print(
            f"Güncellenen: "
            f"{aktarim_sonucu['guncellenen']}"
        )
        print(
            f"Değişmeyen: "
            f"{aktarim_sonucu['degismeyen']}"
        )

    else:
        print(
            "Veritabanı aktarımı yapılmadı."
        )

    print(f"Rapor: {RAPOR_DOSYASI}")


if __name__ == "__main__":
    main()