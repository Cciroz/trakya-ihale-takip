import json
import re
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from bs4 import BeautifulSoup


PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

GIRDI_DOSYASI = (
    CIKTI_KLASORU
    / "sgk_hedef_sehir_ilanlari.json"
)

CIKTI_DOSYASI = (
    CIKTI_KLASORU
    / "sgk_detayli_ilanlar.json"
)

ISTEK_BEKLEME_SURESI = 1.0


def temizle(metin):
    """
    Metindeki gereksiz boşlukları kaldırır.
    """

    if metin is None:
        return ""

    return " ".join(
        str(metin).replace("\xa0", " ").split()
    ).strip()


def anahtar_normalize(metin):
    """
    Alan adlarını karşılaştırmaya uygun hâle getirir.
    """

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

    metin = re.sub(
        r"[^a-z0-9]+",
        " ",
        metin,
    )

    return temizle(metin)


def para_ayristir(metin):
    """
    Türkçe para metnini sayıya dönüştürür.

    Örnek:
    1.250.000,00 TL
    sonuc:
    1250000.00
    """

    if not metin:
        return None

    temiz_metin = temizle(metin)

    temiz_metin = re.sub(
        r"[^\d,.\-]",
        "",
        temiz_metin,
    )

    if not temiz_metin:
        return None

    if "," in temiz_metin:
        temiz_metin = temiz_metin.replace(".", "")
        temiz_metin = temiz_metin.replace(",", ".")
    elif temiz_metin.count(".") > 1:
        temiz_metin = temiz_metin.replace(".", "")

    try:
        return str(
            Decimal(temiz_metin)
        )
    except InvalidOperation:
        return None


def tarih_ayristir(tarih_metni, saat_metni=""):
    """
    Tarih ve saat metnini ISO biçimine dönüştürür.
    """

    tarih_metni = temizle(tarih_metni)
    saat_metni = temizle(saat_metni)

    if not tarih_metni:
        return None

    birlesik = temizle(
        f"{tarih_metni} {saat_metni}"
    )

    formatlar = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%Y-%m-%d",
        "%d.%m.%Y",
    ]

    for tarih_formati in formatlar:
        try:
            return datetime.strptime(
                birlesik,
                tarih_formati,
            ).isoformat()
        except ValueError:
            continue

    return birlesik


def oturum_olustur():
    """
    SGK sayfalarını indirecek HTTP oturumunu oluşturur.
    """

    oturum = requests.Session()

    oturum.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/130.0 Safari/537.36"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,"
                "application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.7",
        }
    )

    return oturum


def detay_sayfasini_indir(oturum, adres):
    """
    İlan detay sayfasını indirir.
    """

    try:
        cevap = oturum.get(
            adres,
            timeout=30,
            allow_redirects=True,
        )
    except requests.RequestException as hata:
        return None, f"Bağlantı hatası: {hata}"

    if cevap.status_code != 200:
        return (
            None,
            f"HTTP durum kodu: {cevap.status_code}",
        )

    if not cevap.encoding:
        cevap.encoding = "utf-8"

    html = cevap.text

    if "captcha" in html.casefold():
        return None, "CAPTCHA tespit edildi."

    return html, None


def olasi_alan_cifti_ekle(alanlar, etiket, deger):
    """
    Etiket ve değer boş değilse alan sözlüğüne ekler.
    """

    etiket = temizle(etiket).rstrip(":")
    deger = temizle(deger)

    if not etiket or not deger:
        return

    normalize_etiket = anahtar_normalize(etiket)

    if not normalize_etiket:
        return

    if normalize_etiket not in alanlar:
        alanlar[normalize_etiket] = {
            "orijinal_etiket": etiket,
            "deger": deger,
        }


def tablo_alanlarini_oku(soup):
    """
    HTML tablolarındaki etiket-değer çiftlerini okur.
    """

    alanlar = {}

    for satir in soup.find_all("tr"):
        hucreler = satir.find_all(
            ["th", "td"],
            recursive=False,
        )

        if len(hucreler) < 2:
            continue

        hucre_metinleri = [
            temizle(
                hucre.get_text(" ", strip=True)
            )
            for hucre in hucreler
        ]

        for indeks in range(
            0,
            len(hucre_metinleri) - 1,
            2,
        ):
            olasi_alan_cifti_ekle(
                alanlar,
                hucre_metinleri[indeks],
                hucre_metinleri[indeks + 1],
            )

    return alanlar


def tanim_listesi_alanlarini_oku(soup):
    """
    HTML dl/dt/dd yapısındaki alanları okur.
    """

    alanlar = {}

    for dt in soup.find_all("dt"):
        dd = dt.find_next_sibling("dd")

        if dd is None:
            continue

        olasi_alan_cifti_ekle(
            alanlar,
            dt.get_text(" ", strip=True),
            dd.get_text(" ", strip=True),
        )

    return alanlar


def form_grubu_alanlarini_oku(soup):
    """
    Label ve yanındaki metin yapılarından veri okur.
    """

    alanlar = {}

    for etiket in soup.find_all(
        ["label", "strong", "b"]
    ):
        etiket_metni = temizle(
            etiket.get_text(" ", strip=True)
        )

        if not etiket_metni:
            continue

        if len(etiket_metni) > 100:
            continue

        sonraki = etiket.find_next_sibling()

        if sonraki is None:
            continue

        deger_metni = temizle(
            sonraki.get_text(" ", strip=True)
        )

        olasi_alan_cifti_ekle(
            alanlar,
            etiket_metni,
            deger_metni,
        )

    return alanlar


def tum_alanlari_oku(soup):
    """
    Farklı HTML yöntemlerinden bulunan alanları birleştirir.
    """

    alanlar = {}

    kaynaklar = [
        tablo_alanlarini_oku(soup),
        tanim_listesi_alanlarini_oku(soup),
        form_grubu_alanlarini_oku(soup),
    ]

    for kaynak in kaynaklar:
        for anahtar, bilgi in kaynak.items():
            if anahtar not in alanlar:
                alanlar[anahtar] = bilgi

    return alanlar


def alan_degeri_bul(alanlar, olasi_adlar):
    """
    Aynı alanın farklı isimlerle yazılabilmesine izin verir.
    """

    normalize_adlar = [
        anahtar_normalize(ad)
        for ad in olasi_adlar
    ]

    for olasi_ad in normalize_adlar:
        if olasi_ad in alanlar:
            return alanlar[olasi_ad]["deger"]

    for alan_adi, bilgi in alanlar.items():
        for olasi_ad in normalize_adlar:
            if (
                olasi_ad in alan_adi
                or alan_adi in olasi_ad
            ):
                return bilgi["deger"]

    return None


def sayfa_basligini_bul(soup):
    """
    Detay sayfasındaki ana başlığı bulur.
    """

    seciciler = [
        "h1",
        "h2",
        "h3",
        ".card-title",
        ".panel-title",
        ".page-title",
    ]

    yasak_basliklar = {
        "araç detayları",
        "gayrimenkul detayları",
        "icra satış ilanları",
        "sorgula",
    }

    for secici in seciciler:
        for eleman in soup.select(secici):
            metin = temizle(
                eleman.get_text(" ", strip=True)
            )

            if not metin:
                continue

            if metin.casefold() in yasak_basliklar:
                continue

            if len(metin) >= 4:
                return metin

    return None


def baslik_olustur(kayit, detay):
    """
    Kaynaktan doğrudan başlık bulunamazsa anlamlı başlık üretir.
    """

    if detay.get("sayfa_basligi"):
        return detay["sayfa_basligi"]

    ilan_numarasi = kayit["ilan_numarasi"]

    if kayit["kategori"] == "arac":
        parcalar = [
            detay.get("marka"),
            detay.get("tur"),
            detay.get("model_yili"),
        ]

        parcalar = [
            str(parca)
            for parca in parcalar
            if parca
        ]

        if parcalar:
            return " ".join(parcalar)

        return f"SGK araç ilanı #{ilan_numarasi}"

    gayrimenkul_turu = (
        detay.get("gayrimenkul_turu")
        or detay.get("mal_turu")
    )

    if gayrimenkul_turu:
        return (
            f"{kayit['sehir']} "
            f"{gayrimenkul_turu}"
        )

    return f"SGK gayrimenkul ilanı #{ilan_numarasi}"


def detay_bilgilerini_oku(html, liste_kaydi):
    """
    Tek bir detay sayfasını standart veri yapısına dönüştürür.
    """

    soup = BeautifulSoup(html, "lxml")
    alanlar = tum_alanlari_oku(soup)

    detay = {
        "sayfa_basligi": sayfa_basligini_bul(soup),

        "ilan_numarasi": alan_degeri_bul(
            alanlar,
            [
                "İlan Numarası",
                "İlan No",
            ],
        ),

        "satis_tipi": alan_degeri_bul(
            alanlar,
            [
                "Satış Tipi",
                "İlan Satış Tipi",
            ],
        ),

        "kategori_detayi": alan_degeri_bul(
            alanlar,
            [
                "Kategori",
                "Mal Ana Tipi",
            ],
        ),

        "tur": alan_degeri_bul(
            alanlar,
            [
                "Tür",
                "Araç Türü",
                "Mal Türü",
            ],
        ),

        "marka": alan_degeri_bul(
            alanlar,
            [
                "Marka",
                "Araç Marka",
            ],
        ),

        "model": alan_degeri_bul(
            alanlar,
            [
                "Model",
                "Araç Model",
            ],
        ),

        "model_yili": alan_degeri_bul(
            alanlar,
            [
                "Model Yılı",
                "Model Yili",
            ],
        ),

        "plaka": alan_degeri_bul(
            alanlar,
            [
                "Plaka",
            ],
        ),

        "renk": alan_degeri_bul(
            alanlar,
            [
                "Renk",
            ],
        ),

        "gayrimenkul_turu": alan_degeri_bul(
            alanlar,
            [
                "Gayrimenkul Türü",
                "Taşınmaz Türü",
                "Mal Alt Tipi",
            ],
        ),

        "il": alan_degeri_bul(
            alanlar,
            [
                "İl",
                "Şehir",
            ],
        ),

        "ilce": alan_degeri_bul(
            alanlar,
            [
                "İlçe",
            ],
        ),

        "mahalle": alan_degeri_bul(
            alanlar,
            [
                "Mahalle",
                "Mahalle Köy",
            ],
        ),

        "ada": alan_degeri_bul(
            alanlar,
            [
                "Ada",
            ],
        ),

        "parsel": alan_degeri_bul(
            alanlar,
            [
                "Parsel",
            ],
        ),

        "yuzolcumu": alan_degeri_bul(
            alanlar,
            [
                "Yüzölçümü",
                "Yüz Ölçümü",
                "Alan",
            ],
        ),

        "adres": alan_degeri_bul(
            alanlar,
            [
                "Adres",
                "Taşınmaz Adresi",
            ],
        ),

        "kurum": alan_degeri_bul(
            alanlar,
            [
                "İlanı Veren Birim",
                "Satış Birimi",
                "Kurum",
                "İcra Servisi",
            ],
        ),

        "satis_esas_bedeli_metni": alan_degeri_bul(
            alanlar,
            [
                "Satışa Esas Bedeli",
                "Satışa Esas Bedel",
                "Muhammen Bedel",
                "Takdir Edilen Kıymet",
            ],
        ),

        "teminat_bedeli_metni": alan_degeri_bul(
            alanlar,
            [
                "Teminat Bedeli",
                "Teminat Tutarı",
            ],
        ),

        "birinci_ihale_tarihi_metni": alan_degeri_bul(
            alanlar,
            [
                "Birinci İhale Tarihi",
                "I. İhale Tarihi",
                "1. İhale Tarihi",
            ],
        ),

        "ikinci_ihale_tarihi_metni": alan_degeri_bul(
            alanlar,
            [
                "İkinci İhale Tarihi",
                "II. İhale Tarihi",
                "2. İhale Tarihi",
            ],
        ),

        "ihale_baslangic_saati": alan_degeri_bul(
            alanlar,
            [
                "İhale Başlangıç Saati",
                "Başlangıç Saati",
            ],
        ),

        "ihale_bitis_saati": alan_degeri_bul(
            alanlar,
            [
                "İhale Bitiş Saati",
                "Bitiş Saati",
            ],
        ),

        "dosya_numarasi": alan_degeri_bul(
            alanlar,
            [
                "Dosya Numarası",
                "Dosya No",
            ],
        ),

        "tum_okunan_alanlar": alanlar,
    }

    detay["satis_esas_bedeli"] = para_ayristir(
        detay["satis_esas_bedeli_metni"]
    )

    detay["teminat_bedeli"] = para_ayristir(
        detay["teminat_bedeli_metni"]
    )

    detay["birinci_ihale_tarihi"] = tarih_ayristir(
        detay["birinci_ihale_tarihi_metni"],
        detay["ihale_baslangic_saati"],
    )

    detay["ikinci_ihale_tarihi"] = tarih_ayristir(
        detay["ikinci_ihale_tarihi_metni"],
        detay["ihale_baslangic_saati"],
    )

    detay["baslik"] = baslik_olustur(
        liste_kaydi,
        detay,
    )

    return detay


def giris_verisini_oku():
    """
    Önceki aşamada oluşturulan hedef şehir JSON dosyasını okur.
    """

    if not GIRDI_DOSYASI.exists():
        raise FileNotFoundError(
            "Girdi dosyası bulunamadı:\n"
            f"{GIRDI_DOSYASI}\n\n"
            "Önce şu komutu çalıştır:\n"
            "python sources\\sgk_collector_test.py"
        )

    veri = json.loads(
        GIRDI_DOSYASI.read_text(
            encoding="utf-8",
        )
    )

    return veri.get("ilanlar", [])


def main():
    print("SGK detay sayfası okuma testi")
    print("Veritabanında değişiklik yapılmayacak.")

    liste_kayitlari = giris_verisini_oku()

    print(
        "Okunacak hedef ilan sayısı: "
        f"{len(liste_kayitlari)}"
    )

    oturum = oturum_olustur()
    detayli_ilanlar = []
    hatalar = []

    for sira, liste_kaydi in enumerate(
        liste_kayitlari,
        start=1,
    ):
        ilan_numarasi = liste_kaydi[
            "ilan_numarasi"
        ]

        adres = liste_kaydi[
            "detay_baglantisi"
        ]

        print()
        print(
            f"[{sira}/{len(liste_kayitlari)}] "
            f"İlan {ilan_numarasi} indiriliyor..."
        )

        html, hata = detay_sayfasini_indir(
            oturum,
            adres,
        )

        if hata:
            print(f"  HATA: {hata}")

            hatalar.append(
                {
                    "ilan_numarasi": ilan_numarasi,
                    "adres": adres,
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

        detayli_ilanlar.append(
            birlesik_kayit
        )

        print(
            f"  Başlık: "
            f"{birlesik_kayit.get('baslik')}"
        )

        print(
            f"  Bedel: "
            f"{birlesik_kayit.get('satis_esas_bedeli_metni')}"
        )

        print(
            f"  İlçe: "
            f"{birlesik_kayit.get('ilce')}"
        )

        print(
            f"  1. ihale: "
            f"{birlesik_kayit.get('birinci_ihale_tarihi')}"
        )

        print(
            f"  2. ihale: "
            f"{birlesik_kayit.get('ikinci_ihale_tarihi')}"
        )

        if sira < len(liste_kayitlari):
            time.sleep(
                ISTEK_BEKLEME_SURESI
            )

    sonuc = {
        "tarama_zamani": datetime.now().isoformat(),
        "girdi_ilan_sayisi": len(liste_kayitlari),
        "basarili_detay_sayisi": len(detayli_ilanlar),
        "hata_sayisi": len(hatalar),
        "hatalar": hatalar,
        "ilanlar": detayli_ilanlar,
    }

    CIKTI_DOSYASI.write_text(
        json.dumps(
            sonuc,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 72)
    print("DETAY TARAMA SONUCU")
    print("=" * 72)
    print(
        f"Girdi ilanı: {len(liste_kayitlari)}"
    )
    print(
        "Başarılı okunan detay: "
        f"{len(detayli_ilanlar)}"
    )
    print(f"Hata: {len(hatalar)}")
    print(f"Sonuç dosyası: {CIKTI_DOSYASI}")
    print()
    print("Veritabanında değişiklik yapılmadı.")


if __name__ == "__main__":
    main()