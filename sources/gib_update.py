import json
import re
import sys
import time
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright


PROJE_KLASORU = Path(__file__).resolve().parent.parent

if str(PROJE_KLASORU) not in sys.path:
    sys.path.insert(
        0,
        str(PROJE_KLASORU),
    )


from app import app
from models import Ilan, db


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

CIKTI_KLASORU = (
    PROJE_KLASORU
    / "test_outputs"
)

LISTE_DOSYASI = (
    CIKTI_KLASORU
    / "gib_bes_sehir_filtreli_liste.json"
)

RAPOR_DOSYASI = (
    CIKTI_KLASORU
    / "gib_son_guncelleme.json"
)

HATA_KLASORU = (
    CIKTI_KLASORU
    / "gib_update_hatalari"
)

ANA_SAYFA_BEKLEME_MS = 6000
SONUC_BEKLEME_MS = 6000
SAYFA_BEKLEME_MS = 3500

SORGULAR_ARASI_BEKLEME = 5
SEHIRLER_ARASI_BEKLEME = 8

MAKSIMUM_SAYFA = 100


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


def sade_metin(metin):
    """
    Türkçe karakterleri ve görünmeyen Unicode
    işaretlerini güvenli karşılaştırma metnine çevirir.
    """

    if metin is None:
        return ""

    metin = str(metin).replace(
        "\xa0",
        " ",
    )

    metin = unicodedata.normalize(
        "NFKD",
        metin,
    )

    metin = "".join(
        karakter
        for karakter in metin
        if not unicodedata.combining(
            karakter
        )
    )

    metin = metin.casefold()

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

    return " ".join(
        metin.split()
    ).strip()


def turkce_buyuk(metin):
    """
    Türkçe i/İ dönüşümünü doğru yapar.
    """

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


def dosya_anahtari(metin):
    """
    Güvenli dosya adı üretir.
    """

    sonuc = re.sub(
        r"[^a-z0-9_-]+",
        "_",
        sade_metin(metin),
    )

    return sonuc.strip("_") or "bilinmeyen"


def ilan_numarasi_bul(adres):
    """
    GİB bağlantısındaki ilanId değerini alır.
    """

    eslesme = re.search(
        r"[?&]ilanId=(\d+)",
        adres,
        flags=re.IGNORECASE,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def para_donustur(metin):
    """
    300.000,00 TL değerini Decimal değerine dönüştürür.
    """

    if not metin:
        return None

    para = re.sub(
        r"[^\d,.\-]",
        "",
        temizle(metin),
    )

    if not para:
        return None

    if "," in para:
        para = para.replace(
            ".",
            "",
        )

        para = para.replace(
            ",",
            ".",
        )

    elif para.count(".") > 1:
        para = para.replace(
            ".",
            "",
        )

    try:
        return Decimal(para)

    except (
        InvalidOperation,
        ValueError,
    ):
        return None


def tarih_donustur(metin):
    """
    GİB kartındaki tarihi datetime değerine dönüştürür.
    """

    if not metin:
        return None

    metin = temizle(metin)

    eslesme = re.search(
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})"
        r"(?:.{0,30}?"
        r"(\d{1,2}[:.]\d{2}(?::\d{2})?))?",
        metin,
        flags=re.IGNORECASE,
    )

    if not eslesme:
        return None

    tarih_metni = temizle(
        eslesme.group(1)
    )

    saat_metni = temizle(
        eslesme.group(2)
    ).replace(
        ".",
        ":",
    )

    birlesik = (
        f"{tarih_metni} {saat_metni}"
        if saat_metni
        else tarih_metni
    )

    formatlar = [
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d.%m.%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
    ]

    for tarih_formati in formatlar:
        try:
            return datetime.strptime(
                birlesik,
                tarih_formati,
            )

        except ValueError:
            continue

    return None


def limit_mesaji_var_mi(sayfa):
    """
    GİB servis istek limiti veya erişim engeli kontrolü.
    """

    try:
        body_metni = sade_metin(
            sayfa.locator(
                "body"
            ).inner_text(
                timeout=10000
            )
        )

    except Exception:
        return None

    ifadeler = [
        "servis istek limiti asildi",
        "lutfen daha sonra deneyiniz",
        "too many requests",
        "access denied",
        "erisim engellendi",
        "captcha",
        "robot olmadiginizi",
    ]

    for ifade in ifadeler:
        if ifade in body_metni:
            return ifade

    return None


def hata_kaydet(
    sayfa,
    dosya_adi,
):
    """
    Hata anındaki HTML ve ekran görüntüsünü kaydeder.
    """

    HATA_KLASORU.mkdir(
        exist_ok=True
    )

    guvenli_ad = dosya_anahtari(
        dosya_adi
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
    """
    GİB ana sayfasını temiz şekilde açar.
    """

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

    sayfa.wait_for_timeout(
        ANA_SAYFA_BEKLEME_MS
    )

    limit = limit_mesaji_var_mi(
        sayfa
    )

    if limit:
        raise RuntimeError(
            "GİB istek limiti tespit edildi: "
            f"{limit}"
        )


def combobox_metinlerini_oku(sayfa):
    """
    Görünür filtre kutularının metinlerini sırasıyla okur.
    """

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
    Açılmış Material UI listesinden tam eşleşen seçeneği seçer.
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
            aday_metni = temizle(
                aday.inner_text(
                    timeout=1500
                )
            )

        except Exception:
            continue

        if not aday_metni:
            continue

        gorunenler.append(
            aday_metni
        )

        if (
            sade_metin(aday_metni)
            != beklenen
        ):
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


def il_sec(
    sayfa,
    sehir,
):
    """
    İlk combobox olan İl alanından hedef şehri seçer.
    """

    kutular = sayfa.get_by_role(
        "combobox"
    )

    if kutular.count() < 4:
        raise RuntimeError(
            "Beklenen dört filtre kutusu bulunamadı."
        )

    il_kutusu = kutular.nth(0)

    il_kutusu.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(700)

    acik_listeden_sec(
        sayfa,
        turkce_buyuk(sehir),
    )

    sayfa.wait_for_timeout(1200)

    kutular = sayfa.get_by_role(
        "combobox"
    )

    secili_il = temizle(
        kutular.nth(0).inner_text(
            timeout=3000
        )
    )

    print(
        f"İl seçiminden sonra: {secili_il}"
    )

    if (
        sade_metin(sehir)
        != sade_metin(secili_il)
    ):
        raise RuntimeError(
            "İl seçimi uygulanmadı. "
            f"Beklenen: {sehir}. "
            f"Görünen: {secili_il}"
        )


def ihale_turu_sec(
    sayfa,
    sehir,
    ihale_turu,
):
    """
    Dördüncü combobox olan İhale Türü alanını seçer.
    """

    kutular = sayfa.get_by_role(
        "combobox"
    )

    if kutular.count() < 4:
        raise RuntimeError(
            "İhale türü için dört filtre kutusu bulunamadı."
        )

    mevcut_il = temizle(
        kutular.nth(0).inner_text(
            timeout=2000
        )
    )

    if (
        sade_metin(sehir)
        != sade_metin(mevcut_il)
    ):
        raise RuntimeError(
            "İhale türü seçilmeden önce şehir sıfırlandı."
        )

    tur_kutusu = kutular.nth(3)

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
        sade_metin(sehir)
        != sade_metin(secili_il)
    ):
        raise RuntimeError(
            "İhale türü seçilirken şehir sıfırlandı."
        )

    if (
        sade_metin(ihale_turu)
        != sade_metin(secili_tur)
    ):
        raise RuntimeError(
            "İhale türü seçimi uygulanmadı."
        )


def ara_butonunu_bul(sayfa):
    """
    İl filtresiyle aynı paneldeki Ara düğmesini bulur.
    """

    il_kutusu = sayfa.get_by_role(
        "combobox"
    ).nth(0)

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

    butonlar = sayfa.locator(
        "button[type='submit']:visible"
    )

    if butonlar.count() == 0:
        return None

    return butonlar.last


def ara_butonuna_bas(
    sayfa,
    sehir,
    ihale_turu,
):
    """
    Filtreleri son kez doğrular ve Ara düğmesine basar.
    """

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
        sade_metin(sehir)
        != sade_metin(secili_il)
    ):
        raise RuntimeError(
            "Ara öncesinde hedef şehir seçili değil."
        )

    if (
        sade_metin(ihale_turu)
        != sade_metin(secili_tur)
    ):
        raise RuntimeError(
            "Ara öncesinde ihale türü seçili değil."
        )

    buton = ara_butonunu_bul(
        sayfa
    )

    if buton is None:
        raise RuntimeError(
            "Ara düğmesi bulunamadı."
        )

    buton.scroll_into_view_if_needed()

    buton.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(
        SONUC_BEKLEME_MS
    )

    limit = limit_mesaji_var_mi(
        sayfa
    )

    if limit:
        raise RuntimeError(
            "GİB istek limiti tespit edildi: "
            f"{limit}"
        )


def kategori_bilgisi_bul(
    kart_metni,
):
    """
    Liste kartındaki GİB kategorisini uygulama kategorisine çevirir.
    """

    metin = sade_metin(
        kart_metni
    )

    if "arac" in metin:
        return {
            "kategori": "arac",
            "kategori_adi": "Araç",
            "ikon": "🚗",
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
            "ikon": "🌳",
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
            "ikon": "🏠",
        }

    # Menkul ve gemi için None döner.
    return None


def kart_konumunu_bul(
    kart_metni,
    varsayilan_sehir,
):
    """
    Kart metninden il ve ilçeyi çıkarmaya çalışır.
    """

    metin = temizle(
        kart_metni
    )

    sehir_buyuk = turkce_buyuk(
        varsayilan_sehir
    )

    desen = re.compile(
        rf"{re.escape(sehir_buyuk)}"
        rf"\s*,\s*"
        rf"([A-ZÇĞİÖŞÜ\s-]+?)"
        rf"(?=\s+(?:Satışa|Satış|₺|1\.|2\.|Araç|"
        rf"Konut|İşyeri|Arsa|Arazi)|$)",
        flags=re.IGNORECASE,
    )

    eslesme = desen.search(
        metin
    )

    if eslesme:
        ilce = temizle(
            eslesme.group(1)
        ).title()

        return (
            varsayilan_sehir,
            ilce,
        )

    basit_eslesme = re.search(
        rf"{re.escape(sehir_buyuk)}"
        rf"\s*,\s*"
        rf"([A-ZÇĞİÖŞÜ\s-]+)",
        metin,
        flags=re.IGNORECASE,
    )

    if basit_eslesme:
        ilce_ham = temizle(
            basit_eslesme.group(1)
        )

        ilce = ilce_ham.split(
            " Satış"
        )[0].split(
            " Araç"
        )[0].split(
            " Konut"
        )[0].split(
            " Arsa"
        )[0].strip().title()

        return (
            varsayilan_sehir,
            ilce or None,
        )

    return (
        varsayilan_sehir,
        None,
    )


def baslik_olustur(
    sehir,
    ilce,
    kategori_adi,
):
    """
    Detay sayfasına girmeden güvenli kart başlığı oluşturur.
    """

    konum = sehir

    if ilce:
        konum = (
            f"{sehir} {ilce}"
        )

    return (
        f"{konum} {kategori_adi} İlanı"
    )


def sayfadaki_ilanlari_oku(
    sayfa,
    sehir,
    asama,
):
    """
    Açık sonuç sayfasındaki hedef ilan kartlarını okur.
    """

    bulunanlar = []
    gorulenler = set()

    baglantilar = sayfa.locator(
        "a[href*='ilanId=']"
    )

    print(
        f"Ham ilan bağlantısı: "
        f"{baglantilar.count()}"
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

        tam_adres = urljoin(
            BASE_URL,
            href,
        )

        ilan_numarasi = ilan_numarasi_bul(
            tam_adres
        )

        if not ilan_numarasi:
            continue

        if ilan_numarasi in gorulenler:
            continue

        sade_kart = sade_metin(
            kart_metni
        )

        # Yanlış şehirden gelen kartı alma.
        if (
            sade_metin(sehir)
            not in sade_kart
        ):
            continue

        # Pazarlık usulü alınmayacak.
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

        # Menkul ve gemi alınmaz.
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

        bulunan_sehir, ilce = (
            kart_konumunu_bul(
                kart_metni,
                sehir,
            )
        )

        bedel_metni = (
            bedel_eslesmesi.group(1)
            + " TL"
            if bedel_eslesmesi
            else None
        )

        ihale_tarihi_metni = (
            temizle(
                tarih_eslesmesi.group(1)
            )
            if tarih_eslesmesi
            else None
        )

        baslik = baslik_olustur(
            bulunan_sehir,
            ilce,
            kategori["kategori_adi"],
        )

        gorulenler.add(
            ilan_numarasi
        )

        bulunanlar.append(
            {
                "ilan_numarasi": (
                    ilan_numarasi
                ),
                "baslik": baslik,
                "sehir": bulunan_sehir,
                "ilce": ilce,
                "kategori": (
                    kategori["kategori"]
                ),
                "kategori_adi": (
                    kategori["kategori_adi"]
                ),
                "ikon": kategori["ikon"],
                "ihale_asamasi": asama,
                "ihale_tarihi_metni": (
                    ihale_tarihi_metni
                ),
                "bedel_metni": (
                    bedel_metni
                ),
                "kart_metni": (
                    kart_metni
                ),
                "adres": tam_adres,
            }
        )

    return bulunanlar


def sonraki_sayfaya_gec(sayfa):
    """
    Sonraki sonuç sayfasına geçer.
    """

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

    onceki_sayfa = ""

    secili = sayfa.locator(
        "button.MuiPaginationItem-page"
        ".Mui-selected"
    ).first

    if secili.count() > 0:
        try:
            onceki_sayfa = temizle(
                secili.inner_text(
                    timeout=2000
                )
            )

        except Exception:
            pass

    ileri.click(
        timeout=10000,
        force=True,
    )

    sayfa.wait_for_timeout(
        SAYFA_BEKLEME_MS
    )

    limit = limit_mesaji_var_mi(
        sayfa
    )

    if limit:
        raise RuntimeError(
            "GİB istek limiti tespit edildi: "
            f"{limit}"
        )

    if onceki_sayfa:
        try:
            sayfa.wait_for_function(
                """
                onceki => {
                    const secili =
                        document.querySelector(
                            "button.MuiPaginationItem-page"
                            + ".Mui-selected"
                        );

                    return secili
                        && secili.innerText.trim()
                        !== onceki;
                }
                """,
                onceki_sayfa,
                timeout=10000,
            )

        except Exception:
            pass

    return True


def filtreyi_tara(
    sayfa,
    sehir,
    ihale_bilgisi,
):
    """
    Bir şehir ve bir ihale aşamasının tüm sayfalarını tarar.
    """

    ana_sayfayi_ac(
        sayfa
    )

    print(
        "Başlangıç filtreleri:",
        " | ".join(
            combobox_metinlerini_oku(
                sayfa
            )
        ),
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
        sehir,
        ihale_bilgisi["secenek"],
    )

    ara_butonuna_bas(
        sayfa,
        sehir,
        ihale_bilgisi["secenek"],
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

        time.sleep(1)

    return tum_ilanlar


def ilanlari_birlestir(
    liste_ilanlari,
):
    """
    Aynı ilan 1. ve 2. ihale sorgularında görünürse
    iki tarihi tek veritabanı kaydında birleştirir.
    """

    benzersiz = {}

    for ilan in liste_ilanlari:
        ilan_numarasi = ilan[
            "ilan_numarasi"
        ]

        if ilan_numarasi not in benzersiz:
            benzersiz[
                ilan_numarasi
            ] = {
                **ilan,
                "birinci_ihale_tarihi": None,
                "ikinci_ihale_tarihi": None,
            }

        mevcut = benzersiz[
            ilan_numarasi
        ]

        if ilan["ihale_asamasi"] == "1":
            mevcut[
                "birinci_ihale_tarihi"
            ] = ilan[
                "ihale_tarihi_metni"
            ]

        elif ilan["ihale_asamasi"] == "2":
            mevcut[
                "ikinci_ihale_tarihi"
            ] = ilan[
                "ihale_tarihi_metni"
            ]

        # Daha güncel sorgudaki kart bilgisini koru.
        if ilan.get("bedel_metni"):
            mevcut["bedel_metni"] = (
                ilan["bedel_metni"]
            )

        if ilan.get("ilce"):
            mevcut["ilce"] = ilan[
                "ilce"
            ]

            mevcut["baslik"] = (
                baslik_olustur(
                    ilan["sehir"],
                    ilan["ilce"],
                    ilan["kategori_adi"],
                )
            )

    return list(
        benzersiz.values()
    )


def veritabanina_aktar(
    ilanlar,
):
    """
    Liste kartlarından okunan GİB ilanlarını
    veritabanına ekler veya günceller.
    """

    eklenen = 0
    guncellenen = 0
    degismeyen = 0
    hatalar = []

    with app.app_context():
        db.create_all()

        for kayit in ilanlar:
            ilan_numarasi = kayit[
                "ilan_numarasi"
            ]

            try:
                mevcut = db.session.scalar(
                    db.select(Ilan).where(
                        Ilan.kaynak_kodu
                        == "GIB",
                        Ilan.ilan_numarasi
                        == ilan_numarasi,
                    )
                )

                birinci_tarih = (
                    tarih_donustur(
                        kayit.get(
                            "birinci_ihale_tarihi"
                        )
                    )
                )

                ikinci_tarih = (
                    tarih_donustur(
                        kayit.get(
                            "ikinci_ihale_tarihi"
                        )
                    )
                )

                bedel = para_donustur(
                    kayit.get(
                        "bedel_metni"
                    )
                )

                if (
                    birinci_tarih
                    and ikinci_tarih
                ):
                    ihale_asamasi = (
                        "1. ve 2. ihale"
                    )

                elif ikinci_tarih:
                    ihale_asamasi = (
                        "2. ihale"
                    )

                elif birinci_tarih:
                    ihale_asamasi = (
                        "1. ihale"
                    )

                else:
                    ihale_asamasi = (
                        "Belirtilmemiş"
                    )

                bilgiler = {
                    "baslik": (
                        kayit["baslik"]
                    ),
                    "sehir": (
                        kayit["sehir"]
                    ),
                    "ilce": (
                        kayit.get("ilce")
                    ),
                    "kategori": (
                        kayit["kategori"]
                    ),
                    "kategori_adi": (
                        kayit[
                            "kategori_adi"
                        ]
                    ),
                    "ikon": (
                        kayit["ikon"]
                    ),
                    "ihale_tarihi": (
                        birinci_tarih
                    ),
                    "ikinci_ihale_tarihi": (
                        ikinci_tarih
                    ),
                    "ihale_asamasi": (
                        ihale_asamasi
                    ),
                    "satis_tipi": (
                        "Açık Artırma"
                    ),
                    "kurum": (
                        "Gelir İdaresi Başkanlığı"
                    ),
                    "kaynak": "GİB",
                    "kaynak_kodu": "GIB",
                    "ilan_numarasi": (
                        ilan_numarasi
                    ),
                    "baglanti": (
                        kayit["adres"]
                    ),
                    "aktif": True,
                }

                if mevcut is None:
                    yeni_ilan = Ilan(
                        **bilgiler,
                        bedel=bedel,
                        yeni=True,
                        son_kontrol_tarihi=(
                            datetime.now()
                        ),
                    )

                    db.session.add(
                        yeni_ilan
                    )

                    eklenen += 1
                    continue

                degisiklik_var = False

                for alan_adi, yeni_deger in (
                    bilgiler.items()
                ):
                    eski_deger = getattr(
                        mevcut,
                        alan_adi,
                    )

                    if (
                        eski_deger
                        == yeni_deger
                    ):
                        continue

                    setattr(
                        mevcut,
                        alan_adi,
                        yeni_deger,
                    )

                    degisiklik_var = True

                # Liste kartında bedel okunamadıysa
                # mevcut doğru bedeli silme.
                if (
                    bedel is not None
                    and mevcut.bedel
                    != bedel
                ):
                    mevcut.bedel = bedel

                    degisiklik_var = True

                mevcut.son_kontrol_tarihi = (
                    datetime.now()
                )

                if degisiklik_var:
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

                print(
                    f"AKTARIM HATASI: "
                    f"{ilan_numarasi} | {hata}"
                )

        if hatalar:
            db.session.rollback()

        else:
            db.session.commit()

    return {
        "basarili": not hatalar,
        "eklenen": (
            eklenen
            if not hatalar
            else 0
        ),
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



def filtreyi_tara_tekrarli(
    sayfa,
    sehir,
    ihale_bilgisi,
    deneme_sayisi=3,
):
    """
    Geçici hatalarda (ör. sayfa açılışında zaman aşımı) aynı filtreyi
    birkaç kez dener. İstek limiti görülürse tekrar denemez.
    """

    for deneme in range(
        1,
        deneme_sayisi + 1,
    ):
        try:
            return filtreyi_tara(
                sayfa,
                sehir,
                ihale_bilgisi,
            )
        except Exception as hata:
            if (
                deneme == deneme_sayisi
                or "istek limiti" in sade_metin(str(hata))
            ):
                raise

            print(
                f"Tekrar denenecek ({deneme}/{deneme_sayisi}): {hata}"
            )
            time.sleep(15 * deneme)

def main():
    baslangic = datetime.now()

    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print(
        "GİB HIZLI LİSTE GÜNCELLEMESİ"
    )
    print("=" * 72)
    print(
        "Detay sayfaları açılmayacak."
    )
    print(
        "Sıra: İl → 1./2. İhale → Ara"
    )
    print(
        "Pazarlık, Menkul ve Gemi alınmayacak."
    )

    liste_ilanlari = []
    liste_hatalari = []
    birlesik_ilanlar = []
    veritabani = None
    limit_algilandi = False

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
            for sehir_sirasi, sehir in enumerate(
                HEDEF_SEHIRLER,
                start=1,
            ):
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
                            filtreyi_tara_tekrarli(
                                sayfa,
                                sehir,
                                ihale_bilgisi,
                            )
                        )

                        liste_ilanlari.extend(
                            bulunanlar
                        )

                        print(
                            f"Filtre toplamı: "
                            f"{len(bulunanlar)}"
                        )

                    except Exception as hata:
                        hata_metni = str(
                            hata
                        )

                        print(
                            f"HATA: {hata_metni}"
                        )

                        liste_hatalari.append(
                            {
                                "sehir": sehir,
                                "ihale_turu": (
                                    ihale_bilgisi[
                                        "secenek"
                                    ]
                                ),
                                "hata": hata_metni,
                            }
                        )

                        hata_kaydet(
                            sayfa,
                            f"{sehir}_"
                            f"{ihale_bilgisi['asama']}",
                        )

                        if (
                            "istek limiti"
                            in sade_metin(
                                hata_metni
                            )
                        ):
                            limit_algilandi = True

                            break

                    time.sleep(
                        SORGULAR_ARASI_BEKLEME
                    )

                if limit_algilandi:
                    break

                if (
                    sehir_sirasi
                    < len(HEDEF_SEHIRLER)
                ):
                    print(
                        f"{SEHIRLER_ARASI_BEKLEME} "
                        "saniye bekleniyor..."
                    )

                    time.sleep(
                        SEHIRLER_ARASI_BEKLEME
                    )

        finally:
            tarayici.close()

    birlesik_ilanlar = (
        ilanlari_birlestir(
            liste_ilanlari
        )
    )

    LISTE_DOSYASI.write_text(
        json.dumps(
            {
                "tarama_zamani": (
                    datetime.now().isoformat()
                ),
                "hedef_sehirler": (
                    HEDEF_SEHIRLER
                ),
                "pazarlik_haric": True,
                "detay_sayfalari_acildi": (
                    False
                ),
                "ham_sonuc_sayisi": len(
                    liste_ilanlari
                ),
                "benzersiz_ilan_sayisi": len(
                    birlesik_ilanlar
                ),
                "hata_sayisi": len(
                    liste_hatalari
                ),
                "hatalar": (
                    liste_hatalari
                ),
                "ilanlar": (
                    birlesik_ilanlar
                ),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if (
        not liste_hatalari
        and not limit_algilandi
    ):
        veritabani = (
            veritabanina_aktar(
                birlesik_ilanlar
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
            bitis - baslangic
        ).total_seconds(),
        "hedef_sehirler": (
            HEDEF_SEHIRLER
        ),
        "ham_sonuc_sayisi": len(
            liste_ilanlari
        ),
        "benzersiz_ilan_sayisi": len(
            birlesik_ilanlar
        ),
        "liste_hatalari": (
            liste_hatalari
        ),
        "limit_algilandi": (
            limit_algilandi
        ),
        "veritabani": (
            veritabani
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
    print("GİB GÜNCELLEME SONUCU")
    print("=" * 72)
    print(
        f"Ham sonuç: "
        f"{len(liste_ilanlari)}"
    )
    print(
        f"Benzersiz ilan: "
        f"{len(birlesik_ilanlar)}"
    )
    print(
        f"Liste hatası: "
        f"{len(liste_hatalari)}"
    )
    print(
        f"Limit algılandı: "
        f"{limit_algilandi}"
    )

    if veritabani:
        print(
            f"Eklenen: "
            f"{veritabani['eklenen']}"
        )
        print(
            f"Güncellenen: "
            f"{veritabani['guncellenen']}"
        )
        print(
            f"Değişmeyen: "
            f"{veritabani['degismeyen']}"
        )
        print(
            f"Aktarım hatası: "
            f"{len(veritabani['hatalar'])}"
        )

    else:
        print(
            "Hata veya limit nedeniyle "
            "veritabanı aktarımı yapılmadı."
        )

    print(
        f"Süre: "
        f"{rapor['sure_saniye']:.1f} saniye"
    )

    print(
        f"Rapor: {RAPOR_DOSYASI}"
    )

    if liste_hatalari or limit_algilandi:
        raise SystemExit(1)


if __name__ == "__main__":
    main()