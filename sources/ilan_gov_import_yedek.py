import json
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path


PROJE_KLASORU = Path(__file__).resolve().parent.parent

if str(PROJE_KLASORU) not in sys.path:
    sys.path.insert(
        0,
        str(PROJE_KLASORU),
    )


from app import app
from models import Ilan, db


GIRDI_DOSYASI = (
    PROJE_KLASORU
    / "test_outputs"
    / "ilan_gov_tekirdag_detaylari.json"
)


def tarih_donustur(metin):
    """
    ISO biçimindeki tarih metnini
    Python datetime nesnesine çevirir.
    """

    if not metin:
        return None

    try:
        return datetime.fromisoformat(
            str(metin)
        )

    except (ValueError, TypeError):
        return None


def para_donustur(metin):
    """
    JSON içindeki para değerini
    Decimal nesnesine çevirir.
    """

    if metin is None:
        return None

    try:
        return Decimal(
            str(metin)
        )

    except (
        InvalidOperation,
        ValueError,
        TypeError,
    ):
        return None


def metni_temizle(metin):
    """
    Boşlukları temizler.
    Boş değer gelirse None döndürür.
    """

    if metin is None:
        return None

    sonuc = " ".join(
        str(metin).split()
    ).strip()

    if not sonuc:
        return None

    return sonuc


def baslik_bul(kayit):
    """
    İlan başlığı boşsa güvenli bir
    varsayılan başlık oluşturur.
    """

    baslik = metni_temizle(
        kayit.get("baslik")
    )

    if baslik:
        return baslik

    ilan_numarasi = str(
        kayit.get(
            "ilan_numarasi",
            "",
        )
    ).strip()

    return (
        "ilan.gov.tr otomobil ilanı "
        f"#{ilan_numarasi}"
    )


def sehir_bul(kayit):
    """
    Bu aktarım Tekirdağ sorgusundan geldiği için
    şehir boşsa Tekirdağ kullanır.
    """

    sehir = metni_temizle(
        kayit.get("sehir")
    )

    if not sehir:
        return "Tekirdağ"

    if "tekirdağ".casefold() in (
        sehir.casefold()
    ):
        return "Tekirdağ"

    return sehir


def kayit_bilgilerini_hazirla(
    kayit,
):
    """
    JSON kaydını veritabanı alanlarına dönüştürür.
    """

    ilk_satis = tarih_donustur(
        kayit.get(
            "ilk_satis_tarihi"
        )
    )

    ikinci_satis = tarih_donustur(
        kayit.get(
            "ikinci_satis_tarihi"
        )
    )

    bedel = para_donustur(
        kayit.get(
            "muhammen_bedel"
        )
    )

    kurum = metni_temizle(
        kayit.get("kurum")
    )

    if not kurum:
        kurum = "İcra/Satış Birimi"

    ilce = metni_temizle(
        kayit.get("ilce")
    )

    detay_baglantisi = (
        metni_temizle(
            kayit.get(
                "detay_baglantisi"
            )
        )
    )

    if not detay_baglantisi:
        raise ValueError(
            "Detay bağlantısı bulunamadı."
        )

    bilgiler = {
        "baslik": baslik_bul(
            kayit
        ),
        "sehir": sehir_bul(
            kayit
        ),
        "ilce": ilce,
        "kategori": "arac",
        "kategori_adi": "Araç",
        "ikon": "🚗",
        "ihale_tarihi": ilk_satis,
        "ikinci_ihale_tarihi": (
            ikinci_satis
        ),
        "ihale_asamasi": (
            "1. ihale"
            if ilk_satis
            else "Belirtilmemiş"
        ),
        "satis_tipi": "İcra satışı",
        "kurum": kurum,
        "kaynak": "ilan.gov.tr",
        "kaynak_kodu": "ILAN_GOV",
        "ilan_numarasi": str(
            kayit["ilan_numarasi"]
        ).strip(),
        "baglanti": (
            detay_baglantisi
        ),
        "aktif": True,
    }

    return bilgiler, bedel


def alanlari_guncelle(
    ilan,
    bilgiler,
):
    """
    Model alanlarını karşılaştırır ve
    gerçekten değişenleri günceller.
    """

    degisiklik_var = False
    degisen_alanlar = []

    for alan_adi, yeni_deger in (
        bilgiler.items()
    ):
        eski_deger = getattr(
            ilan,
            alan_adi,
        )

        if eski_deger == yeni_deger:
            continue

        setattr(
            ilan,
            alan_adi,
            yeni_deger,
        )

        degisiklik_var = True
        degisen_alanlar.append(
            alan_adi
        )

    return (
        degisiklik_var,
        degisen_alanlar,
    )


def ilani_ekle_veya_guncelle(
    kayit,
):
    """
    İlan veritabanında yoksa ekler,
    varsa mevcut kaydı günceller.

    Yeni taramada bedel okunamamışsa,
    mevcut doğru bedel silinmez.
    """

    ilan_numarasi = str(
        kayit["ilan_numarasi"]
    ).strip()

    mevcut_ilan = db.session.scalar(
        db.select(Ilan).where(
            Ilan.kaynak_kodu
            == "ILAN_GOV",
            Ilan.ilan_numarasi
            == ilan_numarasi,
        )
    )

    bilgiler, bedel = (
        kayit_bilgilerini_hazirla(
            kayit
        )
    )

    if mevcut_ilan is None:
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

        return {
            "durum": "eklendi",
            "degisen_alanlar": [],
        }

    degisiklik_var, degisen_alanlar = (
        alanlari_guncelle(
            mevcut_ilan,
            bilgiler,
        )
    )

    # Bedel yeni taramada bulunduysa güncelle.
    # Bulunamadıysa eski doğru bedeli koru.
    if (
        bedel is not None
        and mevcut_ilan.bedel
        != bedel
    ):
        mevcut_ilan.bedel = bedel
        degisiklik_var = True
        degisen_alanlar.append(
            "bedel"
        )

    # Bu alan her başarılı kontrolde güncellenir,
    # fakat ilanı içerik olarak değişmiş saydırmaz.
    mevcut_ilan.son_kontrol_tarihi = (
        datetime.now()
    )

    if degisiklik_var:
        return {
            "durum": "guncellendi",
            "degisen_alanlar": (
                degisen_alanlar
            ),
        }

    return {
        "durum": "degismedi",
        "degisen_alanlar": [],
    }


def json_verisini_oku():
    """
    Detay okuyucunun oluşturduğu
    JSON dosyasını okur ve doğrular.
    """

    if not GIRDI_DOSYASI.exists():
        raise FileNotFoundError(
            "Detay sonuç dosyası "
            "bulunamadı:\n"
            f"{GIRDI_DOSYASI}\n\n"
            "Önce şu komutu çalıştır:\n"
            "python -u "
            "sources\\ilan_gov_detail_test.py"
        )

    veri = json.loads(
        GIRDI_DOSYASI.read_text(
            encoding="utf-8",
        )
    )

    hatalar = veri.get(
        "hatalar",
        [],
    )

    if hatalar:
        print(
            "Detay taramasında hata "
            "bulunduğu için aktarım "
            "durduruldu."
        )

        for hata in hatalar:
            print(hata)

        raise ValueError(
            "Detay taraması hatalı."
        )

    kayitlar = veri.get(
        "ilanlar",
        [],
    )

    return kayitlar


def main():
    print("=" * 72)
    print(
        "ilan.gov.tr VERİTABANI AKTARIMI"
    )
    print("=" * 72)
    print(
        f"Girdi dosyası: {GIRDI_DOSYASI}"
    )

    try:
        kayitlar = json_verisini_oku()

    except Exception as hata:
        print()
        print(f"HATA: {hata}")
        raise SystemExit(1)

    print(
        "Aktarılacak ilan sayısı: "
        f"{len(kayitlar)}"
    )

    eklenen = 0
    guncellenen = 0
    degismeyen = 0
    aktarim_hatalari = []

    with app.app_context():
        db.create_all()

        try:
            for kayit in kayitlar:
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

                    degisen_alanlar = sonuc[
                        "degisen_alanlar"
                    ]

                    if durum == "eklendi":
                        eklenen += 1

                        print(
                            "EKLENDİ: "
                            f"{ilan_numarasi} | "
                            f"{kayit.get('baslik')}"
                        )

                    elif durum == "guncellendi":
                        guncellenen += 1

                        print(
                            "GÜNCELLENDİ: "
                            f"{ilan_numarasi} | "
                            f"{kayit.get('baslik')}"
                        )

                        if degisen_alanlar:
                            print(
                                "  Değişen alanlar: "
                                + ", ".join(
                                    degisen_alanlar
                                )
                            )

                    else:
                        degismeyen += 1

                        print(
                            "DEĞİŞMEDİ: "
                            f"{ilan_numarasi} | "
                            f"{kayit.get('baslik')}"
                        )

                except Exception as hata:
                    aktarim_hatalari.append(
                        {
                            "ilan_numarasi": (
                                ilan_numarasi
                            ),
                            "hata": str(hata),
                        }
                    )

                    print(
                        "HATA: "
                        f"{ilan_numarasi} | "
                        f"{hata}"
                    )

            if aktarim_hatalari:
                db.session.rollback()

                print()
                print(
                    "Hata bulunduğu için bütün "
                    "aktarım geri alındı."
                )

            else:
                db.session.commit()

        except Exception as hata:
            db.session.rollback()

            print()
            print(
                "Beklenmeyen aktarım hatası:"
            )
            print(hata)

            raise

    print()
    print("=" * 72)
    print("AKTARIM SONUCU")
    print("=" * 72)

    if aktarim_hatalari:
        print(
            f"Hatalı ilan: "
            f"{len(aktarim_hatalari)}"
        )
        print(
            "Veritabanında değişiklik "
            "yapılmadı."
        )

        raise SystemExit(1)

    print(f"Eklenen: {eklenen}")
    print(
        f"Güncellenen: {guncellenen}"
    )
    print(
        f"Değişmeyen: {degismeyen}"
    )
    print(
        "Aktarım başarıyla tamamlandı."
    )


if __name__ == "__main__":
    main()