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


VARSAYILAN_GIRDI_DOSYASI = (
    PROJE_KLASORU
    / "test_outputs"
    / "ilan_gov_bes_sehir_detaylari.json"
)


def metni_temizle(metin):
    if metin is None:
        return None

    sonuc = " ".join(
        str(metin).split()
    ).strip()

    return sonuc or None


def tarih_donustur(metin):
    if not metin:
        return None

    try:
        return datetime.fromisoformat(
            str(metin)
        )
    except (ValueError, TypeError):
        return None


def para_donustur(metin):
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


def kategori_bilgisi_bul(kayit):
    """
    Kaynak kategorisini uygulamadaki kategoriye dönüştürür.

    Sonuçlardan biri:
    arac
    konut
    arsa
    """

    ana_kategori = metni_temizle(
        kayit.get("ana_kategori")
    )

    kaynak_kategorisi = metni_temizle(
        kayit.get("kaynak_kategorisi")
    )

    alt_kategori = metni_temizle(
        kayit.get("alt_kategori")
    )

    baslik = metni_temizle(
        kayit.get("baslik")
    )

    birlesik = " ".join(
        deger
        for deger in [
            ana_kategori,
            kaynak_kategorisi,
            alt_kategori,
            baslik,
        ]
        if deger
    ).casefold()

    if (
        ana_kategori
        and ana_kategori.casefold()
        == "vasita"
    ):
        return {
            "kategori": "arac",
            "kategori_adi": "Araç",
            "ikon": "🚗",
        }

    arac_kelimeleri = [
        "otomobil",
        "araç",
        "vasıta",
        "suv",
        "pick-up",
        "pickup",
        "minivan",
        "panelvan",
        "ticari araç",
        "kamyon",
        "kamyonet",
        "motosiklet",
        "traktör",
    ]

    if any(
        kelime in birlesik
        for kelime in arac_kelimeleri
    ):
        return {
            "kategori": "arac",
            "kategori_adi": "Araç",
            "ikon": "🚗",
        }

    arsa_kelimeleri = [
        "arsa",
        "tarla",
        "tarım arazisi",
        "arazi",
        "bağ",
        "bahçe",
        "zeytinlik",
        "meyvelik",
        "fındıklık",
    ]

    if any(
        kelime in birlesik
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


def baslik_bul(kayit):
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

    kategori = kategori_bilgisi_bul(
        kayit
    )

    return (
        f"ilan.gov.tr "
        f"{kategori['kategori_adi']} ilanı "
        f"#{ilan_numarasi}"
    )


def kayit_bilgilerini_hazirla(kayit):
    ilan_numarasi = str(
        kayit.get(
            "ilan_numarasi",
            "",
        )
    ).strip()

    if not ilan_numarasi:
        raise ValueError(
            "İlan numarası bulunamadı."
        )

    detay_baglantisi = metni_temizle(
        kayit.get("detay_baglantisi")
        or kayit.get("adres")
    )

    if not detay_baglantisi:
        raise ValueError(
            "Detay bağlantısı bulunamadı."
        )

    sehir = metni_temizle(
        kayit.get("sehir")
    )

    if not sehir:
        raise ValueError(
            "Şehir bilgisi bulunamadı."
        )

    kategori = kategori_bilgisi_bul(
        kayit
    )

    ilk_satis = tarih_donustur(
        kayit.get("ilk_satis_tarihi")
    )

    ikinci_satis = tarih_donustur(
        kayit.get(
            "ikinci_satis_tarihi"
        )
    )

    bedel = para_donustur(
        kayit.get("muhammen_bedel")
    )

    kurum = metni_temizle(
        kayit.get("kurum")
    )

    if not kurum:
        kurum = "İcra/Satış Birimi"

    bilgiler = {
        "baslik": baslik_bul(kayit),
        "sehir": sehir,
        "ilce": metni_temizle(
            kayit.get("ilce")
        ),
        "kategori": kategori["kategori"],
        "kategori_adi": (
            kategori["kategori_adi"]
        ),
        "ikon": kategori["ikon"],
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
        "ilan_numarasi": ilan_numarasi,
        "baglanti": detay_baglantisi,
        "aktif": True,
    }

    return bilgiler, bedel


def alanlari_guncelle(
    ilan,
    bilgiler,
):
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


def ilani_ekle_veya_guncelle(kayit):
    """
    Dışarıdaki toplu güncelleyici de bu fonksiyonu kullanır.
    """

    ilan_numarasi = str(
        kayit.get(
            "ilan_numarasi",
            "",
        )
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

    (
        degisiklik_var,
        degisen_alanlar,
    ) = alanlari_guncelle(
        mevcut_ilan,
        bilgiler,
    )

    # Bedel yeni taramada bulunduysa güncelle.
    # Bulunamadığında eski doğru bedeli silme.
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


def json_verisini_oku(
    girdi_dosyasi,
):
    if not girdi_dosyasi.exists():
        raise FileNotFoundError(
            "Detay sonuç dosyası "
            "bulunamadı:\n"
            f"{girdi_dosyasi}"
        )

    veri = json.loads(
        girdi_dosyasi.read_text(
            encoding="utf-8",
        )
    )

    hatalar = veri.get(
        "hatalar",
        [],
    )

    if hatalar:
        raise ValueError(
            "Detay tarama dosyasında "
            f"{len(hatalar)} hata var."
        )

    return veri.get(
        "ilanlar",
        [],
    )


def kayitlari_aktar(kayitlar):
    eklenen = 0
    guncellenen = 0
    degismeyen = 0
    hatalar = []

    with app.app_context():
        db.create_all()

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

                durum = sonuc["durum"]

                if durum == "eklendi":
                    eklenen += 1

                elif durum == "guncellendi":
                    guncellenen += 1

                else:
                    degismeyen += 1

                print(
                    f"{durum.upper()}: "
                    f"{ilan_numarasi} | "
                    f"{kayit.get('baslik')}"
                )

                if sonuc[
                    "degisen_alanlar"
                ]:
                    print(
                        "  Değişen alanlar: "
                        + ", ".join(
                            sonuc[
                                "degisen_alanlar"
                            ]
                        )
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

                print(
                    f"HATA: {ilan_numarasi} | "
                    f"{hata}"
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
    girdi_dosyasi = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else VARSAYILAN_GIRDI_DOSYASI
    )

    print("=" * 72)
    print(
        "ilan.gov.tr VERİTABANI AKTARIMI"
    )
    print("=" * 72)
    print(
        f"Girdi dosyası: {girdi_dosyasi}"
    )

    try:
        kayitlar = json_verisini_oku(
            girdi_dosyasi
        )

        print(
            "Aktarılacak ilan: "
            f"{len(kayitlar)}"
        )

        sonuc = kayitlari_aktar(
            kayitlar
        )

    except Exception as hata:
        print()
        print(f"HATA: {hata}")
        raise SystemExit(1)

    print()
    print("=" * 72)
    print("AKTARIM SONUCU")
    print("=" * 72)
    print(
        f"Eklenen: {sonuc['eklenen']}"
    )
    print(
        "Güncellenen: "
        f"{sonuc['guncellenen']}"
    )
    print(
        "Değişmeyen: "
        f"{sonuc['degismeyen']}"
    )
    print(
        "Hatalı: "
        f"{len(sonuc['hatalar'])}"
    )

    if sonuc["basarili"]:
        print(
            "Aktarım başarıyla tamamlandı."
        )
    else:
        print(
            "Hata nedeniyle veritabanında "
            "değişiklik yapılmadı."
        )

        raise SystemExit(1)


if __name__ == "__main__":
    main()