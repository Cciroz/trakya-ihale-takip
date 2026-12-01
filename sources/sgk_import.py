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
    / "sgk_detayli_ilanlar.json"
)


def tarih_donustur(metin):
    """
    ISO biçimindeki tarih metnini Python datetime nesnesine çevirir.
    """

    if not metin:
        return None

    try:
        return datetime.fromisoformat(metin)
    except (ValueError, TypeError):
        return None


def para_donustur(metin):
    """
    JSON içindeki para değerini Decimal nesnesine çevirir.
    """

    if metin is None:
        return None

    try:
        return Decimal(str(metin))
    except (InvalidOperation, ValueError, TypeError):
        return None


def kategori_bilgisi_bul(kayit):
    """
    SGK kayıtlarını uygulamadaki üç ana kategoriden birine dönüştürür.
    """

    kaynak_kategorisi = (
        kayit.get("kategori")
        or ""
    ).casefold()

    baslik = (
        kayit.get("baslik")
        or ""
    ).casefold()

    gayrimenkul_turu = (
        kayit.get("gayrimenkul_turu")
        or ""
    ).casefold()

    birlikte = (
        f"{baslik} {gayrimenkul_turu}"
    )

    if kaynak_kategorisi == "arac":
        return {
            "kategori": "arac",
            "kategori_adi": "Araç",
            "ikon": "🚗",
        }

    arsa_kelimeleri = [
        "arsa",
        "tarla",
        "arazi",
        "bağ",
        "bahçe",
        "zeytinlik",
        "bağlık",
    ]

    if any(
        kelime in birlikte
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


def ilce_bilgisi_bul(kayit):
    """
    İlçe bilgisi yoksa boş bırakır.
    """

    ilce = kayit.get("ilce")

    if not ilce:
        return None

    return str(ilce).strip()


def baslik_bilgisi_bul(kayit):
    """
    Başlık yoksa güvenli bir varsayılan başlık üretir.
    """

    baslik = kayit.get("baslik")

    if baslik:
        return str(baslik).strip()

    kategori = kayit.get("kategori")
    ilan_numarasi = kayit.get(
        "ilan_numarasi",
        "",
    )

    if kategori == "arac":
        return (
            f"SGK araç ilanı "
            f"#{ilan_numarasi}"
        )

    return (
        f"SGK gayrimenkul ilanı "
        f"#{ilan_numarasi}"
    )


def json_verisini_oku():
    """
    Detay testinin oluşturduğu JSON dosyasını okur.
    """

    if not GIRDI_DOSYASI.exists():
        raise FileNotFoundError(
            "Detaylı SGK sonuç dosyası bulunamadı:\n"
            f"{GIRDI_DOSYASI}\n\n"
            "Önce şu komutu çalıştır:\n"
            "python -u sources\\sgk_detail_test.py"
        )

    veri = json.loads(
        GIRDI_DOSYASI.read_text(
            encoding="utf-8",
        )
    )

    return veri.get("ilanlar", [])


def ilani_ekle_veya_guncelle(kayit):
    """
    İlan veritabanında varsa günceller, yoksa ekler.
    """

    ilan_numarasi = str(
        kayit["ilan_numarasi"]
    ).strip()

    mevcut_ilan = db.session.scalar(
        db.select(Ilan).where(
            Ilan.kaynak_kodu == "SGK",
            Ilan.ilan_numarasi
            == ilan_numarasi,
        )
    )

    kategori = kategori_bilgisi_bul(
        kayit
    )

    satis_tipi = (
        kayit.get("satis_tipi")
        or "Belirtilmemiş"
    )

    birinci_ihale = tarih_donustur(
        kayit.get(
            "birinci_ihale_tarihi"
        )
        or kayit.get("ihale_tarihi")
    )

    ikinci_ihale = tarih_donustur(
        kayit.get(
            "ikinci_ihale_tarihi"
        )
    )

    bedel = para_donustur(
        kayit.get(
            "satis_esas_bedeli"
        )
    )

    bilgiler = {
        "baslik": baslik_bilgisi_bul(
            kayit
        ),
        "sehir": kayit.get(
            "sehir",
            "Belirtilmemiş",
        ),
        "ilce": ilce_bilgisi_bul(
            kayit
        ),
        "kategori": kategori[
            "kategori"
        ],
        "kategori_adi": kategori[
            "kategori_adi"
        ],
        "ikon": kategori["ikon"],
        "bedel": bedel,
        "ihale_tarihi": birinci_ihale,
        "ikinci_ihale_tarihi": (
            ikinci_ihale
        ),
        "ihale_asamasi": (
            "1. ihale"
            if birinci_ihale
            else satis_tipi
        ),
        "satis_tipi": satis_tipi,
        "kurum": (
            kayit.get("kurum")
            or "Sosyal Güvenlik Kurumu"
        ),
        "kaynak": "SGK",
        "kaynak_kodu": "SGK",
        "ilan_numarasi": ilan_numarasi,
        "baglanti": kayit[
            "detay_baglantisi"
        ],
        "aktif": True,
        "son_kontrol_tarihi": (
            datetime.now()
        ),
    }

    if mevcut_ilan is None:
        yeni_ilan = Ilan(
            **bilgiler,
            yeni=True,
        )

        db.session.add(yeni_ilan)

        return "eklendi"

    for alan_adi, deger in bilgiler.items():
        setattr(
            mevcut_ilan,
            alan_adi,
            deger,
        )

    return "guncellendi"


def main():
    print("SGK ilanlarını veritabanına aktarma")
    print(f"Girdi dosyası: {GIRDI_DOSYASI}")

    kayitlar = json_verisini_oku()

    print(
        f"JSON içindeki ilan sayısı: "
        f"{len(kayitlar)}"
    )

    eklenen = 0
    guncellenen = 0
    hatali = 0

    with app.app_context():
        db.create_all()

        for kayit in kayitlar:
            ilan_numarasi = kayit.get(
                "ilan_numarasi"
            )

            try:
                sonuc = ilani_ekle_veya_guncelle(
                    kayit
                )

                if sonuc == "eklendi":
                    eklenen += 1
                    durum = "EKLENDİ"
                else:
                    guncellenen += 1
                    durum = "GÜNCELLENDİ"

                print(
                    f"{durum}: "
                    f"{ilan_numarasi} | "
                    f"{kayit.get('baslik')}"
                )

            except Exception as hata:
                hatali += 1

                print(
                    f"HATA: {ilan_numarasi} | "
                    f"{hata}"
                )

        if hatali == 0:
            db.session.commit()
        else:
            print()
            print(
                "Hata bulunduğu için aktarım "
                "geri alındı."
            )
            db.session.rollback()

    print()
    print("=" * 60)
    print("AKTARIM SONUCU")
    print("=" * 60)
    print(f"Eklenen ilan: {eklenen}")
    print(
        f"Güncellenen ilan: {guncellenen}"
    )
    print(f"Hatalı ilan: {hatali}")

    if hatali == 0:
        print(
            "Aktarım başarıyla tamamlandı."
        )
    else:
        print(
            "Veritabanında değişiklik yapılmadı."
        )


if __name__ == "__main__":
    main()