import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path


PROJE_KLASORU = Path(__file__).resolve().parent.parent
SOURCES_KLASORU = PROJE_KLASORU / "sources"
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

SGK_SCRIPT = (
    SOURCES_KLASORU
    / "sgk_update.py"
)

ILAN_GOV_SCRIPT = (
    SOURCES_KLASORU
    / "ilan_gov_update_all.py"
)

GIB_SCRIPT = (
    SOURCES_KLASORU
    / "gib_update.py"
)

SGK_RAPORU = (
    CIKTI_KLASORU
    / "sgk_son_guncelleme.json"
)

ILAN_GOV_RAPORU = (
    CIKTI_KLASORU
    / "ilan_gov_tum_kategoriler_rapor.json"
)

GIB_RAPORU = (
    CIKTI_KLASORU
    / "gib_son_guncelleme.json"
)

BIRLESIK_RAPOR = (
    CIKTI_KLASORU
    / "tum_kaynaklar_son_guncelleme.json"
)

LOG_DOSYASI = (
    CIKTI_KLASORU
    / "tum_kaynaklar_update.log"
)

# Mevcut web arayüzü hâlâ bu dosyayı okuyorsa,
# işlem sonunda birleşik rapor buraya da yazılır.
WEB_RAPORU = SGK_RAPORU

# Kaynakların en fazla çalışma süreleri.
SGK_ZAMAN_ASIMI = 1800
ILAN_GOV_ZAMAN_ASIMI = 10800
GIB_ZAMAN_ASIMI = 3600


def json_oku(dosya_yolu):
    """
    JSON raporunu güvenli biçimde okur.
    """

    if not dosya_yolu.exists():
        return None

    try:
        return json.loads(
            dosya_yolu.read_text(
                encoding="utf-8",
            )
        )

    except (
        OSError,
        json.JSONDecodeError,
    ):
        return None


def sayiya_cevir(deger):
    """
    Raporlardaki sayısal değerleri güvenli biçimde int yapar.
    """

    try:
        return int(
            deger or 0
        )

    except (
        TypeError,
        ValueError,
    ):
        return 0


def veritabani_bolumunu_bul(rapor):
    """
    Kaynak raporundaki veritabanı sonucunu bulur.
    """

    if not isinstance(
        rapor,
        dict,
    ):
        return {}

    veritabani = rapor.get(
        "veritabani"
    )

    if isinstance(
        veritabani,
        dict,
    ):
        return veritabani

    # Bazı raporlar sayıları doğrudan kök seviyede tutabilir.
    return rapor


def kaynak_sayilarini_bul(rapor):
    """
    Kaynak raporundaki ekleme/güncelleme sayılarını standartlaştırır.
    """

    veritabani = (
        veritabani_bolumunu_bul(
            rapor
        )
    )

    return {
        "eklenen": sayiya_cevir(
            veritabani.get(
                "eklenen"
            )
        ),
        "guncellenen": sayiya_cevir(
            veritabani.get(
                "guncellenen"
            )
        ),
        "degismeyen": sayiya_cevir(
            veritabani.get(
                "degismeyen"
            )
        ),
        "pasif_yapilan": sayiya_cevir(
            veritabani.get(
                "pasif_yapilan"
            )
        ),
        "hata_sayisi": len(
            veritabani.get(
                "hatalar",
                [],
            )
            or []
        ),
    }


def log_yaz(metin):
    """
    Metni hem terminale hem ana log dosyasına yazar.
    """

    print(
        metin,
        flush=True,
    )

    with LOG_DOSYASI.open(
        "a",
        encoding="utf-8",
    ) as log:
        log.write(
            f"{metin}\n"
        )


def kaynak_calistir(
    kaynak_adi,
    script_yolu,
    rapor_yolu,
    zaman_asimi,
):
    """
    Bir kaynak güncelleyicisini çalıştırır.

    Alt programın çıktısı bekletilmez:
    terminale ve log dosyasına canlı olarak yazılır.
    """

    baslangic = datetime.now()

    log_yaz("")
    log_yaz("=" * 72)
    log_yaz(
        f"{kaynak_adi} GÜNCELLEMESİ"
    )
    log_yaz("=" * 72)
    log_yaz(
        f"Başlangıç: "
        f"{baslangic:%d.%m.%Y %H:%M:%S}"
    )
    log_yaz(
        f"Dosya: {script_yolu}"
    )

    if not script_yolu.exists():
        bitis = datetime.now()

        return {
            "kaynak": kaynak_adi,
            "basarili": False,
            "baslangic_zamani": (
                baslangic.isoformat()
            ),
            "bitis_zamani": (
                bitis.isoformat()
            ),
            "sure_saniye": (
                bitis - baslangic
            ).total_seconds(),
            "cikis_kodu": None,
            "hata": (
                "Güncelleme dosyası "
                f"bulunamadı: {script_yolu}"
            ),
            "rapor": None,
            "sayilar": {
                "eklenen": 0,
                "guncellenen": 0,
                "degismeyen": 0,
                "pasif_yapilan": 0,
                "hata_sayisi": 1,
            },
        }

    try:
        islem = subprocess.Popen(
            [
                sys.executable,
                "-u",
                str(script_yolu),
            ],
            cwd=str(
                PROJE_KLASORU
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        if islem.stdout is None:
            raise RuntimeError(
                "Alt işlem çıktısı açılamadı."
            )

        for satir in iter(
            islem.stdout.readline,
            "",
        ):
            temiz_satir = satir.rstrip(
                "\r\n"
            )

            if temiz_satir:
                log_yaz(
                    temiz_satir
                )

        try:
            cikis_kodu = islem.wait(
                timeout=zaman_asimi
            )

        except subprocess.TimeoutExpired:
            islem.kill()
            islem.wait()

            bitis = datetime.now()

            hata_metni = (
                f"{kaynak_adi} güncellemesi "
                f"{zaman_asimi} saniyelik "
                "zaman sınırını aştı."
            )

            log_yaz(
                f"HATA: {hata_metni}"
            )

            return {
                "kaynak": kaynak_adi,
                "basarili": False,
                "baslangic_zamani": (
                    baslangic.isoformat()
                ),
                "bitis_zamani": (
                    bitis.isoformat()
                ),
                "sure_saniye": (
                    bitis - baslangic
                ).total_seconds(),
                "cikis_kodu": None,
                "hata": hata_metni,
                "rapor": None,
                "sayilar": {
                    "eklenen": 0,
                    "guncellenen": 0,
                    "degismeyen": 0,
                    "pasif_yapilan": 0,
                    "hata_sayisi": 1,
                },
            }

        bitis = datetime.now()

        kaynak_raporu = json_oku(
            rapor_yolu
        )

        sayilar = kaynak_sayilarini_bul(
            kaynak_raporu
        )

        basarili = (
            cikis_kodu == 0
        )

        hata_metni = None

        if not basarili:
            hata_metni = (
                f"{kaynak_adi} işlemi "
                f"{cikis_kodu} çıkış koduyla "
                "tamamlandı."
            )

        log_yaz("")
        log_yaz(
            f"{kaynak_adi} sonucu: "
            f"{'Başarılı' if basarili else 'Hatalı'}"
        )
        log_yaz(
            f"{kaynak_adi} süresi: "
            f"{(bitis - baslangic).total_seconds():.1f} saniye"
        )
        log_yaz(
            f"{kaynak_adi} eklenen: "
            f"{sayilar['eklenen']}"
        )
        log_yaz(
            f"{kaynak_adi} güncellenen: "
            f"{sayilar['guncellenen']}"
        )
        log_yaz(
            f"{kaynak_adi} değişmeyen: "
            f"{sayilar['degismeyen']}"
        )

        return {
            "kaynak": kaynak_adi,
            "basarili": basarili,
            "baslangic_zamani": (
                baslangic.isoformat()
            ),
            "bitis_zamani": (
                bitis.isoformat()
            ),
            "sure_saniye": (
                bitis - baslangic
            ).total_seconds(),
            "cikis_kodu": (
                cikis_kodu
            ),
            "hata": hata_metni,
            "rapor": kaynak_raporu,
            "sayilar": sayilar,
        }

    except Exception as hata:
        bitis = datetime.now()

        hata_metni = str(
            hata
        )

        log_yaz(
            f"HATA: {kaynak_adi} | "
            f"{hata_metni}"
        )

        return {
            "kaynak": kaynak_adi,
            "basarili": False,
            "baslangic_zamani": (
                baslangic.isoformat()
            ),
            "bitis_zamani": (
                bitis.isoformat()
            ),
            "sure_saniye": (
                bitis - baslangic
            ).total_seconds(),
            "cikis_kodu": None,
            "hata": hata_metni,
            "rapor": None,
            "sayilar": {
                "eklenen": 0,
                "guncellenen": 0,
                "degismeyen": 0,
                "pasif_yapilan": 0,
                "hata_sayisi": 1,
            },
        }


def toplam_sayilari_hesapla(
    kaynak_sonuclari,
):
    """
    Üç kaynağın sayılarını tek sonuçta toplar.
    """

    toplam = {
        "eklenen": 0,
        "guncellenen": 0,
        "degismeyen": 0,
        "pasif_yapilan": 0,
        "hata_sayisi": 0,
    }

    for sonuc in kaynak_sonuclari:
        sayilar = sonuc.get(
            "sayilar",
            {},
        )

        for alan in toplam:
            toplam[alan] += (
                sayiya_cevir(
                    sayilar.get(
                        alan
                    )
                )
            )

    return toplam


def rapor_kaydet(rapor):
    """
    Birleşik raporu yazar.

    Web arayüzünün eski rapor yolunu kullanması durumunda
    aynı birleşik rapor SGK rapor yoluna da yazılır.
    """

    rapor_metni = json.dumps(
        rapor,
        ensure_ascii=False,
        indent=2,
        default=str,
    )

    BIRLESIK_RAPOR.write_text(
        rapor_metni,
        encoding="utf-8",
    )

    WEB_RAPORU.write_text(
        rapor_metni,
        encoding="utf-8",
    )


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    baslangic = datetime.now()

    LOG_DOSYASI.write_text(
        (
            "Tüm kaynaklar güncelleme logu\n"
            f"Başlangıç: {baslangic.isoformat()}\n"
        ),
        encoding="utf-8",
    )

    log_yaz("=" * 72)
    log_yaz(
        "TÜM İLAN KAYNAKLARINI GÜNCELLE"
    )
    log_yaz("=" * 72)
    log_yaz(
        f"Başlangıç: "
        f"{baslangic:%d.%m.%Y %H:%M:%S}"
    )
    log_yaz(
        "Çalışma sırası: "
        "SGK → ilan.gov.tr → GİB"
    )

    kaynak_sonuclari = []

    # 1. SGK
    sgk_sonucu = kaynak_calistir(
        kaynak_adi="SGK",
        script_yolu=SGK_SCRIPT,
        rapor_yolu=SGK_RAPORU,
        zaman_asimi=SGK_ZAMAN_ASIMI,
    )

    kaynak_sonuclari.append(
        sgk_sonucu
    )

    # 2. ilan.gov.tr
    ilan_gov_sonucu = kaynak_calistir(
        kaynak_adi="ilan.gov.tr",
        script_yolu=ILAN_GOV_SCRIPT,
        rapor_yolu=ILAN_GOV_RAPORU,
        zaman_asimi=ILAN_GOV_ZAMAN_ASIMI,
    )

    kaynak_sonuclari.append(
        ilan_gov_sonucu
    )

    # 3. GİB
    # GİB hızlı liste yöntemi kullanır.
    # Detay sayfaları açılmaz.
    gib_sonucu = kaynak_calistir(
        kaynak_adi="GİB",
        script_yolu=GIB_SCRIPT,
        rapor_yolu=GIB_RAPORU,
        zaman_asimi=GIB_ZAMAN_ASIMI,
    )

    kaynak_sonuclari.append(
        gib_sonucu
    )

    toplam_sayilar = (
        toplam_sayilari_hesapla(
            kaynak_sonuclari
        )
    )

    basarili = all(
        sonuc.get(
            "basarili",
            False,
        )
        for sonuc in kaynak_sonuclari
    )

    hatalar = [
        {
            "kaynak": sonuc[
                "kaynak"
            ],
            "hata": sonuc.get(
                "hata"
            ),
        }
        for sonuc in kaynak_sonuclari
        if not sonuc.get(
            "basarili",
            False,
        )
    ]

    bitis = datetime.now()

    rapor = {
        "basarili": basarili,
        "baslangic_zamani": (
            baslangic.isoformat()
        ),
        "bitis_zamani": (
            bitis.isoformat()
        ),
        "sure_saniye": (
            bitis - baslangic
        ).total_seconds(),
        "calisma_sirasi": [
            "SGK",
            "ilan.gov.tr",
            "GİB",
        ],
        "kaynak_sonuclari": (
            kaynak_sonuclari
        ),
        "sgk": sgk_sonucu.get(
            "rapor"
        ),
        "ilan_gov": (
            ilan_gov_sonucu.get(
                "rapor"
            )
        ),
        "gib": gib_sonucu.get(
            "rapor"
        ),
        "veritabani": {
            "basarili": basarili,
            **toplam_sayilar,
            "hatalar": hatalar,
        },
        "hatalar": hatalar,
    }

    rapor_kaydet(
        rapor
    )

    log_yaz("")
    log_yaz("=" * 72)
    log_yaz(
        "TÜM KAYNAKLAR SONUCU"
    )
    log_yaz("=" * 72)

    for sonuc in kaynak_sonuclari:
        log_yaz(
            f"{sonuc['kaynak']}: "
            f"{'Başarılı' if sonuc['basarili'] else 'Hatalı'}"
        )

    log_yaz(
        f"Toplam eklenen: "
        f"{toplam_sayilar['eklenen']}"
    )
    log_yaz(
        f"Toplam güncellenen: "
        f"{toplam_sayilar['guncellenen']}"
    )
    log_yaz(
        f"Toplam değişmeyen: "
        f"{toplam_sayilar['degismeyen']}"
    )
    log_yaz(
        f"Toplam pasif yapılan: "
        f"{toplam_sayilar['pasif_yapilan']}"
    )
    log_yaz(
        f"Toplam hata: "
        f"{len(hatalar)}"
    )
    log_yaz(
        f"Toplam süre: "
        f"{rapor['sure_saniye']:.1f} saniye"
    )
    log_yaz(
        f"Birleşik rapor: "
        f"{BIRLESIK_RAPOR}"
    )
    log_yaz(
        f"Log dosyası: "
        f"{LOG_DOSYASI}"
    )

    if hatalar:
        log_yaz("")
        log_yaz(
            "Başarısız kaynaklar:"
        )

        for hata in hatalar:
            log_yaz(
                f"- {hata['kaynak']}: "
                f"{hata['hata']}"
            )

        raise SystemExit(1)

    log_yaz("")
    log_yaz(
        "Üç kaynak başarıyla güncellendi."
    )


if __name__ == "__main__":
    main()