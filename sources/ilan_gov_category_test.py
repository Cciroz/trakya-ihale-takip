import json
import re
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright


BASE_URL = "https://www.ilan.gov.tr"

ANA_KATEGORILER = {
    "vasita": (
        "https://www.ilan.gov.tr/"
        "ilan/kategori/2/vasita?ats=2"
    ),
    "emlak": (
        "https://www.ilan.gov.tr/"
        "ilan/kategori/1/emlak?ats=2"
    ),
}

PROJE_KLASORU = Path(__file__).resolve().parent.parent

CIKTI_KLASORU = (
    PROJE_KLASORU
    / "test_outputs"
)

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_kategoriler.json"
)

EKRAN_KLASORU = (
    CIKTI_KLASORU
    / "ilan_gov_kategori_ekranlari"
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


def kategori_adi_temizle(metin):
    """
    Kategori adının sonundaki ilan sayısını kaldırır.

    Örnek:
    Otomobil (153) -> Otomobil
    Arsa (425) -> Arsa
    """

    metin = temizle(metin)

    metin = re.sub(
        r"\s*\(\d+\)\s*$",
        "",
        metin,
    )

    return temizle(metin)


def kategori_numarasi_bul(adres):
    """
    Kategori URL'sindeki kategori numarasını bulur.

    Örnek:
    /ilan/kategori/89/otomobil
    sonuc:
    89
    """

    eslesme = re.search(
        r"/ilan/kategori/(\d+)/",
        adres,
    )

    if not eslesme:
        return None

    return eslesme.group(1)


def erisim_engeli_var_mi(sayfa):
    """
    CAPTCHA veya erişim engeli olup olmadığını kontrol eder.
    """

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


def kategori_sayfasini_ac(
    sayfa,
    kategori_adi,
    adres,
):
    """
    Kategori sayfasını açar.
    """

    print()
    print("=" * 72)
    print(
        f"{kategori_adi.upper()} "
        "KATEGORİSİ İNCELENİYOR"
    )
    print("=" * 72)
    print(f"Adres: {adres}")

    cevap = sayfa.goto(
        adres,
        wait_until="domcontentloaded",
        timeout=60000,
    )

    if cevap is not None:
        print(
            f"HTTP durum kodu: "
            f"{cevap.status}"
        )

        if cevap.status >= 400:
            raise RuntimeError(
                f"HTTP {cevap.status}"
            )

    sayfa.wait_for_timeout(10000)

    engel = erisim_engeli_var_mi(
        sayfa
    )

    if engel:
        raise RuntimeError(
            "Erişim kontrolü tespit edildi: "
            f"{engel}"
        )

    print(
        f"Son adres: {sayfa.url}"
    )


def alt_kategorileri_bul(
    sayfa,
    ana_kategori_adi,
    ana_kategori_adresi,
):
    """
    Açık sayfadaki alt kategori bağlantılarını bulur.
    """

    ana_kategori_numarasi = (
        kategori_numarasi_bul(
            ana_kategori_adresi
        )
    )

    baglantilar = sayfa.locator(
        "a[href*='/ilan/kategori/']"
    )

    bulunanlar = []
    gorulen_adresler = set()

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

            metin = temizle(
                baglanti.inner_text(
                    timeout=2000
                )
            )

        except Exception:
            continue

        if not href or not metin:
            continue

        tam_adres = urljoin(
            BASE_URL,
            href,
        )

        kategori_numarasi = (
            kategori_numarasi_bul(
                tam_adres
            )
        )

        if not kategori_numarasi:
            continue

        # Ana kategorinin kendisini alt kategori sayma.
        if (
            kategori_numarasi
            == ana_kategori_numarasi
        ):
            continue

        if tam_adres in gorulen_adresler:
            continue

        temiz_ad = kategori_adi_temizle(
            metin
        )

        # Menü ve navigasyon bağlantılarını dışarıda bırak.
        yasak_adlar = {
            "tüm ilanlar",
            "ilan ara",
            "detaylı arama",
            "ana sayfa",
            "vasıta",
            "emlak",
        }

        if temiz_ad.casefold() in {
            ad.casefold()
            for ad in yasak_adlar
        }:
            continue

        # Çok uzun metinler kategori değildir.
        if len(temiz_ad) > 100:
            continue

        gorulen_adresler.add(
            tam_adres
        )

        ilan_sayisi = None

        sayi_eslesmesi = re.search(
            r"\((\d+)\)\s*$",
            metin,
        )

        if sayi_eslesmesi:
            ilan_sayisi = int(
                sayi_eslesmesi.group(1)
            )

        bulunanlar.append(
            {
                "ana_kategori": (
                    ana_kategori_adi
                ),
                "kategori_numarasi": (
                    kategori_numarasi
                ),
                "ad": temiz_ad,
                "gorunen_metin": metin,
                "ilan_sayisi": ilan_sayisi,
                "adres": tam_adres,
            }
        )

    return bulunanlar


def kategorileri_sadeleştir(
    kategoriler,
):
    """
    Sayfada aynı kategori birden fazla kez görünüyorsa
    tek kayda indirir.
    """

    benzersiz = {}

    for kategori in kategoriler:
        anahtar = (
            kategori["kategori_numarasi"],
            kategori["ad"].casefold(),
        )

        if anahtar not in benzersiz:
            benzersiz[anahtar] = kategori
            continue

        mevcut = benzersiz[
            anahtar
        ]

        if (
            mevcut.get("ilan_sayisi")
            is None
            and kategori.get("ilan_sayisi")
            is not None
        ):
            benzersiz[
                anahtar
            ] = kategori

    sonuc = list(
        benzersiz.values()
    )

    sonuc.sort(
        key=lambda kayit: (
            kayit["ad"].casefold()
        )
    )

    return sonuc


def uygun_kategorileri_isaretle(
    ana_kategori,
    kategoriler,
):
    """
    Bizim takip etmek istediğimiz kategorileri işaretler.
    """

    if ana_kategori == "vasita":
        uygun_kelimeler = [
            "otomobil",
            "arazi",
            "suv",
            "pick-up",
            "pickup",
            "minivan",
            "panelvan",
            "ticari",
            "kamyon",
            "kamyonet",
            "otobüs",
            "minibüs",
            "motosiklet",
            "traktör",
            "iş makinesi",
            "iş makineleri",
        ]

    else:
        uygun_kelimeler = [
            "konut",
            "daire",
            "müstakil",
            "villa",
            "işyeri",
            "iş yeri",
            "dükkan",
            "mağaza",
            "ofis",
            "arsa",
            "tarla",
            "arazi",
            "bağ",
            "bahçe",
        ]

    for kategori in kategoriler:
        ad_kucuk = kategori[
            "ad"
        ].casefold()

        kategori["takip_edilecek"] = any(
            kelime in ad_kucuk
            for kelime in uygun_kelimeler
        )

    return kategoriler


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    EKRAN_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print(
        "ilan.gov.tr KATEGORİ KEŞİF TESTİ"
    )
    print("=" * 72)
    print(
        "Bu test veritabanını değiştirmez."
    )

    tum_sonuclar = {}
    hatalar = []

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
            for (
                ana_kategori,
                adres,
            ) in ANA_KATEGORILER.items():
                try:
                    kategori_sayfasini_ac(
                        sayfa,
                        ana_kategori,
                        adres,
                    )

                    ekran_dosyasi = (
                        EKRAN_KLASORU
                        / (
                            f"{ana_kategori}.png"
                        )
                    )

                    sayfa.screenshot(
                        path=str(
                            ekran_dosyasi
                        ),
                        full_page=True,
                    )

                    kategoriler = (
                        alt_kategorileri_bul(
                            sayfa,
                            ana_kategori,
                            adres,
                        )
                    )

                    kategoriler = (
                        kategorileri_sadeleştir(
                            kategoriler
                        )
                    )

                    kategoriler = (
                        uygun_kategorileri_isaretle(
                            ana_kategori,
                            kategoriler,
                        )
                    )

                    tum_sonuclar[
                        ana_kategori
                    ] = {
                        "ana_kategori_adresi": adres,
                        "kategori_sayisi": len(
                            kategoriler
                        ),
                        "kategoriler": kategoriler,
                    }

                    print()
                    print(
                        f"Bulunan alt kategori: "
                        f"{len(kategoriler)}"
                    )

                    for kategori in kategoriler:
                        takip = (
                            "EVET"
                            if kategori[
                                "takip_edilecek"
                            ]
                            else "HAYIR"
                        )

                        print()
                        print(
                            f"- {kategori['ad']}"
                        )
                        print(
                            "  Kategori No: "
                            f"{kategori['kategori_numarasi']}"
                        )
                        print(
                            "  İlan Sayısı: "
                            f"{kategori['ilan_sayisi']}"
                        )
                        print(
                            "  Takip edilecek: "
                            f"{takip}"
                        )
                        print(
                            "  Adres: "
                            f"{kategori['adres']}"
                        )

                except Exception as hata:
                    hata_metni = str(
                        hata
                    )

                    print(
                        f"{ana_kategori} hatası: "
                        f"{hata_metni}"
                    )

                    hatalar.append(
                        {
                            "ana_kategori": (
                                ana_kategori
                            ),
                            "hata": hata_metni,
                        }
                    )

        finally:
            tarayici.close()

    sonuc = {
        "tarama_zamani": (
            __import__(
                "datetime"
            ).datetime.now().isoformat()
        ),
        "hata_sayisi": len(
            hatalar
        ),
        "hatalar": hatalar,
        "sonuclar": tum_sonuclar,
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
    print("KATEGORİ TESTİ SONUCU")
    print("=" * 72)

    for (
        ana_kategori,
        bilgi,
    ) in tum_sonuclar.items():
        print(
            f"{ana_kategori}: "
            f"{bilgi['kategori_sayisi']} "
            "alt kategori"
        )

        takip_edilecek_sayi = sum(
            1
            for kategori
            in bilgi["kategoriler"]
            if kategori[
                "takip_edilecek"
            ]
        )

        print(
            "  Takip edilecek: "
            f"{takip_edilecek_sayi}"
        )

    print(
        f"Hata: {len(hatalar)}"
    )
    print(
        f"Sonuç dosyası: "
        f"{JSON_DOSYASI}"
    )
    print()
    print(
        "Veritabanında değişiklik yapılmadı."
    )


if __name__ == "__main__":
    main()