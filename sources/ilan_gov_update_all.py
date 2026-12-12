import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright


PROJE_KLASORU = Path(__file__).resolve().parent.parent

if str(PROJE_KLASORU) not in sys.path:
    sys.path.insert(
        0,
        str(PROJE_KLASORU),
    )


from app import app
from models import db
from sources.ilan_gov_categories import (
    HEDEF_SEHIRLER,
    ILAN_GOV_KATEGORILERI,
)
from sources.ilan_gov_detail_test import (
    detay_bilgilerini_oku,
)
from sources.ilan_gov_import import (
    ilani_ekle_veya_guncelle,
)
from sources.ilan_gov_update_otomobil_yedek import (
    dosya_adi_anahtari,
    erisim_engeli_var_mi,
    hata_dosyasi_kaydet,
    ilan_ara_panelini_ac,
    ilan_yeri_listesini_ac,
    ilanlari_oku,
    alttaki_ilan_ara_butonuna_bas,
    sayfayi_ac,
    secili_sehri_oku,
    sehri_sec,
)


CIKTI_KLASORU = (
    PROJE_KLASORU
    / "test_outputs"
)

LISTE_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tum_kategoriler_liste.json"
)

DETAY_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tum_kategoriler_detay.json"
)

RAPOR_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tum_kategoriler_rapor.json"
)

HATA_KLASORU = (
    CIKTI_KLASORU
    / "ilan_gov_tum_kategoriler_hatalari"
)

SEHIRLER_ARASI_BEKLEME = 3
KATEGORILER_ARASI_BEKLEME = 4
DETAYLAR_ARASI_BEKLEME = 1


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin)
        .replace("\xa0", " ")
        .split()
    ).strip()


def uygulama_kategorisi_bul(
    ana_kategori,
    kategori_adi,
):
    """
    ilan.gov.tr kategorisini uygulamadaki
    araç, konut veya arsa kategorisine dönüştürür.
    """

    ana_kategori = temizle(
        ana_kategori
    ).casefold()

    kategori_adi_kucuk = temizle(
        kategori_adi
    ).casefold()

    if ana_kategori == "vasita":
        return {
            "kategori": "arac",
            "kategori_adi": "Araç",
            "ikon": "🚗",
        }

    arsa_kelimeleri = [
        "arsa",
        "tarla",
        "tarım arazisi",
        "bağ",
        "bahçe",
        "arazi",
    ]

    if any(
        kelime in kategori_adi_kucuk
        for kelime in arsa_kelimeleri
    ):
        return {
            "kategori": "arsa",
            "kategori_adi": "Arsa ve Arazi",
            "ikon": "🌳",
        }

    return {
        "kategori": "konut",
        "kategori_adi": "Konut ve İşyeri",
        "ikon": "🏠",
    }


def hata_kaydet(
    sayfa,
    anahtar,
):
    HATA_KLASORU.mkdir(
        exist_ok=True
    )

    try:
        sayfa.screenshot(
            path=str(
                HATA_KLASORU
                / f"{anahtar}.png"
            ),
            full_page=True,
        )
    except Exception:
        pass

    try:
        (
            HATA_KLASORU
            / f"{anahtar}.html"
        ).write_text(
            sayfa.content(),
            encoding="utf-8",
        )
    except Exception:
        pass


def sehri_arayarak_sec(
    sayfa,
    sehir,
):
    """
    Yedek yöntem: şehir listesindeki öğeyi doğrudan sayfa içinde (DOM)
    bulup tıklar. Liste geç yüklenirse 15 saniyeye kadar bekler.
    Bulamazsa listede görünenleri log'a yazar.
    """

    betik = """(sehir) => {
        const kucuk = (m) => (m || "").toLocaleLowerCase("tr-TR")
            .replace(/\\s*\\(\\d+\\)\\s*$/, "").replace(/\\s+/g, " ").trim();
        const bilesen = document.querySelector("igt-fe-dropdown-async-address");
        if (!bilesen) return { durum: "bilesen-yok" };
        let ogeler = [...bilesen.querySelectorAll(".ngx-select__item")];
        if (!ogeler.length) {
            const ac = bilesen.querySelector(".ngx-select__toggle");
            if (ac) { ac.scrollIntoView({ block: "center" }); ac.click(); }
            return { durum: "acildi" };
        }
        const hedef = ogeler.find((o) => kucuk(o.textContent) === kucuk(sehir));
        if (!hedef) {
            return { durum: "bulunamadi", adet: ogeler.length,
                     ornek: ogeler.slice(0, 20).map((o) => o.textContent.trim()) };
        }
        hedef.scrollIntoView({ block: "nearest" });
        hedef.click();
        return { durum: "secildi" };
    }"""

    son_sonuc = None

    for _ in range(8):
        try:
            son_sonuc = sayfa.evaluate(
                betik,
                sehir,
            )
        except Exception as hata:
            son_sonuc = {
                "durum": "hata",
                "hata": str(hata),
            }

        if son_sonuc.get("durum") == "secildi":
            sayfa.wait_for_timeout(3000)
            return True

        sayfa.wait_for_timeout(2000)

    print(
        f"Yedek şehir seçimi başarısız ({sehir}):",
        json.dumps(
            son_sonuc,
            ensure_ascii=False,
        )[:1500],
    )
    return False


def kategori_sehir_tara_tekrarli(
    sayfa,
    kategori,
    sehir,
    deneme_sayisi=3,
):
    """
    Geçici hatalarda (zaman aşımı, liste geç yüklenmesi)
    aynı kategori ve şehri birkaç kez dener.
    Erişim engeli görülürse tekrar denemez.
    """

    for deneme in range(
        1,
        deneme_sayisi + 1,
    ):
        try:
            return kategori_sehir_tara(
                sayfa,
                kategori,
                sehir,
            )
        except Exception as hata:
            if (
                deneme == deneme_sayisi
                or "Erişim kontrolü" in str(hata)
            ):
                raise

            print(
                f"Tekrar denenecek ({deneme}/{deneme_sayisi}): {hata}"
            )
            time.sleep(10 * deneme)


def kategori_sehir_tara(
    sayfa,
    kategori,
    sehir,
):
    kategori_adi = kategori["ad"]
    kategori_adresi = kategori["adres"]
    ana_kategori = kategori[
        "ana_kategori"
    ]

    print()
    print("=" * 72)
    print(
        f"{kategori_adi} | {sehir}"
    )
    print("=" * 72)

    sayfayi_ac(
        sayfa,
        kategori_adresi,
        f"{kategori_adi} sayfası",
        bekleme=6000,
    )

    engel = erisim_engeli_var_mi(
        sayfa
    )

    if engel:
        raise RuntimeError(
            "Erişim kontrolü tespit edildi: "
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
    ) and not sehri_arayarak_sec(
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
            "Şehir doğrulanamadı. "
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
            "Filtre sonrasında erişim "
            f"kontrolü tespit edildi: {engel}"
        )

    ilanlar = ilanlari_oku(
        sayfa,
        sehir,
    )

    uygulama_kategorisi = (
        uygulama_kategorisi_bul(
            ana_kategori,
            kategori_adi,
        )
    )

    for ilan in ilanlar:
        ilan["ana_kategori"] = (
            ana_kategori
        )
        ilan["kaynak_kategorisi"] = (
            kategori_adi
        )
        ilan["alt_kategori"] = (
            kategori_adi
        )
        ilan["kategori"] = (
            uygulama_kategorisi[
                "kategori"
            ]
        )
        ilan["kategori_adi"] = (
            uygulama_kategorisi[
                "kategori_adi"
            ]
        )
        ilan["ikon"] = (
            uygulama_kategorisi[
                "ikon"
            ]
        )

    print(
        "Bulunan ilan:",
        len(ilanlar),
    )

    return ilanlar


def ilanlari_tekillestir(
    ilanlar,
):
    """
    Aynı ilan birden fazla kategoride görünürse
    ilan numarasına göre tek kayıt bırakır.
    """

    benzersiz = {}

    for ilan in ilanlar:
        ilan_numarasi = str(
            ilan.get(
                "ilan_numarasi",
                "",
            )
        ).strip()

        if not ilan_numarasi:
            continue

        if ilan_numarasi not in benzersiz:
            benzersiz[
                ilan_numarasi
            ] = ilan

    return list(
        benzersiz.values()
    )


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
        f"Toplam ilan: {toplam}"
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
            f"{liste_kaydi.get('alt_kategori')} | "
            f"{ilan_numarasi}"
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

            sayfa.wait_for_timeout(
                7000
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

            detay["ana_kategori"] = (
                liste_kaydi[
                    "ana_kategori"
                ]
            )

            detay["kaynak_kategorisi"] = (
                liste_kaydi[
                    "kaynak_kategorisi"
                ]
            )

            detay["alt_kategori"] = (
                liste_kaydi[
                    "alt_kategori"
                ]
            )

            detay["kategori"] = (
                liste_kaydi[
                    "kategori"
                ]
            )

            detay["kategori_adi"] = (
                liste_kaydi[
                    "kategori_adi"
                ]
            )

            detay["ikon"] = (
                liste_kaydi[
                    "ikon"
                ]
            )

            detayli_ilanlar.append(
                detay
            )

            print(
                "Başlık:",
                detay.get("baslik"),
            )
            print(
                "Kurum:",
                detay.get("kurum"),
            )
            print(
                "Bedel:",
                detay.get(
                    "muhammen_bedel_metni"
                ),
            )
            print(
                "1. ihale:",
                detay.get(
                    "ilk_satis_tarihi"
                ),
            )
            print(
                "2. ihale:",
                detay.get(
                    "ikinci_satis_tarihi"
                ),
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
                    "kategori": (
                        liste_kaydi.get(
                            "alt_kategori"
                        )
                    ),
                    "adres": adres,
                    "hata": hata_metni,
                }
            )

            hata_kaydet(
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

                print(
                    f"{durum.upper()}: "
                    f"{ilan_numarasi}"
                )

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


def main():
    baslangic = datetime.now()

    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    print("=" * 72)
    print(
        "ilan.gov.tr TÜM KATEGORİLER "
        "VE BEŞ ŞEHİR GÜNCELLEMESİ"
    )
    print("=" * 72)
    print(
        f"Kategori: "
        f"{len(ILAN_GOV_KATEGORILERI)}"
    )
    print(
        f"Şehir: {len(HEDEF_SEHIRLER)}"
    )
    print(
        "Toplam filtre sorgusu: "
        f"{len(ILAN_GOV_KATEGORILERI) * len(HEDEF_SEHIRLER)}"
    )

    liste_ilanlari = []
    liste_hatalari = []
    detayli_ilanlar = []
    detay_hatalari = []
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
            for kategori in (
                ILAN_GOV_KATEGORILERI
            ):
                for sehir in (
                    HEDEF_SEHIRLER
                ):
                    try:
                        bulunanlar = (
                            kategori_sehir_tara_tekrarli(
                                sayfa,
                                kategori,
                                sehir,
                            )
                        )

                        liste_ilanlari.extend(
                            bulunanlar
                        )

                    except Exception as hata:
                        hata_metni = str(
                            hata
                        )

                        print(
                            "TARAMA HATASI | "
                            f"{kategori['ad']} | "
                            f"{sehir} | "
                            f"{hata_metni}"
                        )

                        liste_hatalari.append(
                            {
                                "kategori": (
                                    kategori["ad"]
                                ),
                                "sehir": sehir,
                                "hata": hata_metni,
                            }
                        )

                        hata_kaydet(
                            sayfa,
                            "liste_"
                            + dosya_adi_anahtari(
                                kategori["ad"]
                            )
                            + "_"
                            + dosya_adi_anahtari(
                                sehir
                            ),
                        )

                    time.sleep(
                        SEHIRLER_ARASI_BEKLEME
                    )

                time.sleep(
                    KATEGORILER_ARASI_BEKLEME
                )

            liste_ilanlari = (
                ilanlari_tekillestir(
                    liste_ilanlari
                )
            )

            LISTE_DOSYASI.write_text(
                json.dumps(
                    {
                        "tarama_zamani": (
                            datetime.now().isoformat()
                        ),
                        "kategori_sayisi": len(
                            ILAN_GOV_KATEGORILERI
                        ),
                        "sehir_sayisi": len(
                            HEDEF_SEHIRLER
                        ),
                        "ilan_sayisi": len(
                            liste_ilanlari
                        ),
                        "liste_hatalari": (
                            liste_hatalari
                        ),
                        "ilanlar": (
                            liste_ilanlari
                        ),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            if not liste_hatalari:
                (
                    detayli_ilanlar,
                    detay_hatalari,
                ) = detaylari_oku(
                    sayfa,
                    liste_ilanlari,
                )

        finally:
            tarayici.close()

    DETAY_DOSYASI.write_text(
        json.dumps(
            {
                "tarama_zamani": (
                    datetime.now().isoformat()
                ),
                "girdi_ilan_sayisi": len(
                    liste_ilanlari
                ),
                "basarili_detay_sayisi": len(
                    detayli_ilanlar
                ),
                "hata_sayisi": len(
                    detay_hatalari
                ),
                "hatalar": (
                    detay_hatalari
                ),
                "ilanlar": (
                    detayli_ilanlar
                ),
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
        "kategori_sayisi": len(
            ILAN_GOV_KATEGORILERI
        ),
        "sehir_sayisi": len(
            HEDEF_SEHIRLER
        ),
        "filtre_sorgusu_sayisi": (
            len(ILAN_GOV_KATEGORILERI)
            * len(HEDEF_SEHIRLER)
        ),
        "liste_ilan_sayisi": len(
            liste_ilanlari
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
        f"{len(liste_ilanlari)}"
    )
    print(
        f"Detayı okunan: "
        f"{len(detayli_ilanlar)}"
    )
    print(
        f"Liste hatası: "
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
            "Hata nedeniyle veritabanı "
            "aktarımı yapılmadı."
        )

    print(
        f"Rapor: {RAPOR_DOSYASI}"
    )


if __name__ == "__main__":
    main()