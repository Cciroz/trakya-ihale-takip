import json
import sys
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests


PROJE_KLASORU = Path(__file__).resolve().parent.parent

if str(PROJE_KLASORU) not in sys.path:
    sys.path.insert(
        0,
        str(PROJE_KLASORU),
    )


from app import app
from models import Ilan, db
from sources.sgk_collector_test import (
    hedef_sehirleri_sec,
    kategori_sayfalarini_tara,
    oturum_olustur,
    sehir_ozeti_olustur,
)
from sources.sgk_detail_test import (
    detay_bilgilerini_oku,
    detay_sayfasini_indir,
)


CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

GUNCELLEME_RAPORU = (
    CIKTI_KLASORU
    / "sgk_son_guncelleme.json"
)

ISTEK_BEKLEME_SURESI = 1.0


def tarih_donustur(metin):
    """
    ISO tarih metnini Python datetime nesnesine çevirir.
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
    Para bilgisini veritabanına uygun Decimal değerine çevirir.
    """

    if metin is None:
        return None

    try:
        return Decimal(str(metin))
    except (
        InvalidOperation,
        ValueError,
        TypeError,
    ):
        return None


def kategori_bilgisi_bul(kayit):
    """
    SGK kategorisini uygulamanın üç ana kategorisine çevirir.
    """

    kaynak_kategorisi = str(
        kayit.get("kategori") or ""
    ).casefold()

    baslik = str(
        kayit.get("baslik") or ""
    ).casefold()

    gayrimenkul_turu = str(
        kayit.get("gayrimenkul_turu") or ""
    ).casefold()

    kategori_detayi = str(
        kayit.get("kategori_detayi") or ""
    ).casefold()

    birlikte = (
        f"{baslik} "
        f"{gayrimenkul_turu} "
        f"{kategori_detayi}"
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
        "fındıklık",
        "meyvelik",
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


def baslik_bilgisi_bul(kayit):
    """
    Başlık boşsa anlaşılır bir başlık üretir.
    """

    mevcut_baslik = kayit.get("baslik")

    if mevcut_baslik:
        return str(mevcut_baslik).strip()

    ilan_numarasi = str(
        kayit.get("ilan_numarasi") or ""
    )

    if kayit.get("kategori") == "arac":
        return (
            f"SGK araç ilanı "
            f"#{ilan_numarasi}"
        )

    return (
        f"SGK gayrimenkul ilanı "
        f"#{ilan_numarasi}"
    )


def ilani_ekle_veya_guncelle(kayit):
    """
    İlan yoksa ekler, varsa mevcut ilanı günceller.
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
        "sehir": str(
            kayit.get("sehir")
            or "Belirtilmemiş"
        ),
        "ilce": (
            str(kayit["ilce"]).strip()
            if kayit.get("ilce")
            else None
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
        "baglanti": str(
            kayit["detay_baglantisi"]
        ),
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

    degisiklik_var = False

    for alan_adi, yeni_deger in bilgiler.items():
        eski_deger = getattr(
            mevcut_ilan,
            alan_adi,
        )

        if eski_deger != yeni_deger:
            setattr(
                mevcut_ilan,
                alan_adi,
                yeni_deger,
            )

            degisiklik_var = True

    if degisiklik_var:
        return "guncellendi"

    return "degismedi"


def sgk_listelerini_tara(oturum):
    """
    SGK araç ve gayrimenkul listelerinin tamamını tarar.
    Yalnızca beş hedef şehirdeki ilanları döndürür.
    """

    tum_kayitlar = []

    for kategori in [
        "arac",
        "gayrimenkul",
    ]:
        kategori_kayitlari = (
            kategori_sayfalarini_tara(
                oturum=oturum,
                kategori=kategori,
            )
        )

        tum_kayitlar.extend(
            kategori_kayitlari
        )

    hedef_kayitlar = hedef_sehirleri_sec(
        tum_kayitlar
    )

    return tum_kayitlar, hedef_kayitlar


def detaylari_tara(
    oturum,
    hedef_kayitlar,
):
    """
    Hedef şehir ilanlarının detay sayfalarını indirir.
    """

    detayli_kayitlar = []
    hatalar = []

    toplam = len(hedef_kayitlar)

    print()
    print("=" * 72)
    print("HEDEF İLAN DETAYLARI OKUNUYOR")
    print("=" * 72)

    for sira, liste_kaydi in enumerate(
        hedef_kayitlar,
        start=1,
    ):
        ilan_numarasi = liste_kaydi[
            "ilan_numarasi"
        ]

        detay_adresi = liste_kaydi[
            "detay_baglantisi"
        ]

        print(
            f"[{sira}/{toplam}] "
            f"İlan {ilan_numarasi}...",
            end=" ",
            flush=True,
        )

        html, hata = detay_sayfasini_indir(
            oturum,
            detay_adresi,
        )

        if hata:
            print(f"HATA: {hata}")

            hatalar.append(
                {
                    "ilan_numarasi": (
                        ilan_numarasi
                    ),
                    "adres": detay_adresi,
                    "hata": hata,
                }
            )

            continue

        detay = detay_bilgilerini_oku(
            html,
            liste_kaydi,
        )

        birlesik_kayit = {
            **liste_kaydi,
            **detay,
        }

        detayli_kayitlar.append(
            birlesik_kayit
        )

        print(
            f"{birlesik_kayit.get('baslik')} | "
            f"{birlesik_kayit.get('satis_esas_bedeli_metni')}"
        )

        if sira < toplam:
            time.sleep(
                ISTEK_BEKLEME_SURESI
            )

    return detayli_kayitlar, hatalar


def mevcut_olmayanlari_pasif_yap(
    gorulen_ilan_numaralari,
):
    """
    Bu başarılı taramada bulunmayan SGK ilanlarını pasif yapar.

    Bu işlem yalnızca bütün detaylar hatasız okunduğunda çağrılmalıdır.
    """

    sgk_ilanlari = db.session.scalars(
        db.select(Ilan).where(
            Ilan.kaynak_kodu == "SGK"
        )
    ).all()

    pasif_yapilan = 0

    for ilan in sgk_ilanlari:
        if (
            ilan.ilan_numarasi
            not in gorulen_ilan_numaralari
            and ilan.aktif
        ):
            ilan.aktif = False
            ilan.yeni = False
            pasif_yapilan += 1

    return pasif_yapilan


def veritabanini_guncelle(
    detayli_kayitlar,
    detay_hatalari,
):
    """
    Okunan SGK ilanlarını veritabanına aktarır.
    """

    eklenen = 0
    guncellenen = 0
    degismeyen = 0
    pasif_yapilan = 0
    aktarim_hatalari = []

    gorulen_numaralar = {
        str(kayit["ilan_numarasi"])
        for kayit in detayli_kayitlar
    }

    with app.app_context():
        db.create_all()

        try:
            for kayit in detayli_kayitlar:
                ilan_numarasi = kayit.get(
                    "ilan_numarasi"
                )

                try:
                    durum = (
                        ilani_ekle_veya_guncelle(
                            kayit
                        )
                    )

                    if durum == "eklendi":
                        eklenen += 1
                    elif durum == "guncellendi":
                        guncellenen += 1
                    else:
                        degismeyen += 1

                except Exception as hata:
                    aktarim_hatalari.append(
                        {
                            "ilan_numarasi": (
                                ilan_numarasi
                            ),
                            "hata": str(hata),
                        }
                    )

            if (
                not detay_hatalari
                and not aktarim_hatalari
            ):
                pasif_yapilan = (
                    mevcut_olmayanlari_pasif_yap(
                        gorulen_numaralar
                    )
                )

            if aktarim_hatalari:
                db.session.rollback()

                return {
                    "basarili": False,
                    "eklenen": 0,
                    "guncellenen": 0,
                    "degismeyen": 0,
                    "pasif_yapilan": 0,
                    "hatalar": aktarim_hatalari,
                }

            db.session.commit()

        except Exception:
            db.session.rollback()
            raise

    return {
        "basarili": True,
        "eklenen": eklenen,
        "guncellenen": guncellenen,
        "degismeyen": degismeyen,
        "pasif_yapilan": pasif_yapilan,
        "hatalar": aktarim_hatalari,
    }


def rapor_kaydet(rapor):
    """
    Son güncelleme sonucunu JSON dosyasına kaydeder.
    """

    CIKTI_KLASORU.mkdir(exist_ok=True)

    GUNCELLEME_RAPORU.write_text(
        json.dumps(
            rapor,
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )


def main():
    baslangic_zamani = datetime.now()

    print("=" * 72)
    print("SGK TEK KOMUT GÜNCELLEME")
    print("=" * 72)
    print(
        "Başlangıç: "
        f"{baslangic_zamani:%d.%m.%Y %H:%M:%S}"
    )
    print(
        "Veri kaynağı: SGK İcra Satış İlanları"
    )
    print(
        "Hedef şehirler: Edirne, Kırklareli, "
        "Tekirdağ, Çanakkale, Balıkesir"
    )
    print()

    oturum = oturum_olustur()

    try:
        tum_kayitlar, hedef_kayitlar = (
            sgk_listelerini_tara(
                oturum
            )
        )

        print()
        print(
            "SGK'da okunan toplam ilan: "
            f"{len(tum_kayitlar)}"
        )
        print(
            "Hedef şehirlerde bulunan: "
            f"{len(hedef_kayitlar)}"
        )

        sehir_ozeti = (
            sehir_ozeti_olustur(
                hedef_kayitlar
            )
        )

        for sehir, sayi in (
            sehir_ozeti.items()
        ):
            print(f"  {sehir}: {sayi}")

        detayli_kayitlar, detay_hatalari = (
            detaylari_tara(
                oturum=oturum,
                hedef_kayitlar=hedef_kayitlar,
            )
        )

        aktarim_sonucu = veritabanini_guncelle(
            detayli_kayitlar=detayli_kayitlar,
            detay_hatalari=detay_hatalari,
        )

        bitis_zamani = datetime.now()
        sure = (
            bitis_zamani
            - baslangic_zamani
        ).total_seconds()

        rapor = {
            "baslangic_zamani": (
                baslangic_zamani.isoformat()
            ),
            "bitis_zamani": (
                bitis_zamani.isoformat()
            ),
            "sure_saniye": sure,
            "toplam_okunan": len(
                tum_kayitlar
            ),
            "hedef_ilani": len(
                hedef_kayitlar
            ),
            "detay_okunan": len(
                detayli_kayitlar
            ),
            "detay_hata_sayisi": len(
                detay_hatalari
            ),
            "detay_hatalari": (
                detay_hatalari
            ),
            "sehir_ozeti": sehir_ozeti,
            "veritabani": aktarim_sonucu,
        }

        rapor_kaydet(rapor)

        print()
        print("=" * 72)
        print("GÜNCELLEME SONUCU")
        print("=" * 72)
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
        print(
            f"Pasif yapılan: "
            f"{aktarim_sonucu['pasif_yapilan']}"
        )
        print(
            f"Detay hatası: "
            f"{len(detay_hatalari)}"
        )
        print(
            f"Süre: {sure:.1f} saniye"
        )
        print(
            f"Rapor: {GUNCELLEME_RAPORU}"
        )

        if aktarim_sonucu["basarili"]:
            print(
                "SGK güncellemesi başarıyla "
                "tamamlandı."
            )
        else:
            print(
                "Veritabanı aktarımı başarısız."
            )

    except KeyboardInterrupt:
        print()
        print(
            "Güncelleme kullanıcı tarafından "
            "durduruldu."
        )

    except requests.RequestException as hata:
        print()
        print(
            f"SGK bağlantı hatası: {hata}"
        )

    except Exception as hata:
        print()
        print(
            "Beklenmeyen güncelleme hatası:"
        )
        print(str(hata))

        hata_raporu = {
            "baslangic_zamani": (
                baslangic_zamani.isoformat()
            ),
            "bitis_zamani": (
                datetime.now().isoformat()
            ),
            "basarili": False,
            "hata": str(hata),
        }

        rapor_kaydet(hata_raporu)


if __name__ == "__main__":
    main()