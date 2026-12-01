import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://net.sgk.gov.tr"

LISTE_SAYFALARI = {
    "arac": (
        BASE_URL
        + "/IcraSatisIlanlariSunumu/Anasayfa/"
        + "AracIlanlariListele"
    ),
    "gayrimenkul": (
        BASE_URL
        + "/IcraSatisIlanlariSunumu/Anasayfa/"
        + "GayrimenkulIlanlariListele"
    ),
}

HEDEF_SEHIRLER = {
    "edirne": "Edirne",
    "kirklareli": "Kırklareli",
    "tekirdag": "Tekirdağ",
    "canakkale": "Çanakkale",
    "balikesir": "Balıkesir",
}

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

# Güvenlik sınırı:
# SGK beklenmedik şekilde sonsuz sayfa üretirse program burada durur.
MAKSIMUM_SAYFA = 200

# SGK sunucusuna art arda çok hızlı istek göndermemek için.
ISTEK_BEKLEME_SURESI = 1.0


def turkce_kucult(metin):
    """
    Türkçe şehir adlarını karşılaştırmak için normalize eder.
    """

    if metin is None:
        return ""

    metin = str(metin).strip()

    ceviri_tablosu = str.maketrans(
        {
            "I": "ı",
            "İ": "i",
            "Ş": "ş",
            "Ğ": "ğ",
            "Ü": "ü",
            "Ö": "ö",
            "Ç": "ç",
        }
    )

    return metin.translate(ceviri_tablosu).casefold()


def sehir_anahtari_olustur(metin):
    """
    Edirne, Kırklareli gibi şehirleri karşılaştırmak için
    Türkçe karakterlerden bağımsız anahtar üretir.
    """

    metin = turkce_kucult(metin)

    ceviri_tablosu = str.maketrans(
        {
            "ı": "i",
            "ş": "s",
            "ğ": "g",
            "ü": "u",
            "ö": "o",
            "ç": "c",
        }
    )

    return metin.translate(ceviri_tablosu).strip()


def temizle(metin):
    """
    Gereksiz boşlukları kaldırır.
    """

    if metin is None:
        return ""

    return " ".join(str(metin).split()).strip()


def oturum_olustur():
    """
    SGK sayfalarını indirecek istek oturumunu oluşturur.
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


def sayfayi_indir(oturum, adres):
    """
    Bir SGK sayfasını indirir.
    Başarısız olursa None döndürür.
    """

    try:
        cevap = oturum.get(
            adres,
            timeout=30,
            allow_redirects=True,
        )
    except requests.RequestException as hata:
        print(f"  Bağlantı hatası: {hata}")
        return None

    if cevap.status_code != 200:
        print(
            "  Sayfa indirilemedi. "
            f"HTTP kodu: {cevap.status_code}"
        )
        return None

    if not cevap.encoding:
        cevap.encoding = "utf-8"

    html = cevap.text

    sayfa_metni = html.casefold()

    if "captcha" in sayfa_metni:
        print("  CAPTCHA tespit edildi. Tarama durduruluyor.")
        return None

    return html


def tarih_ve_saat_ayristir(tarih_metni, saat_metni):
    """
    SGK listesindeki tarih ve saati tek ISO metnine dönüştürür.

    Örnek:
    2026-11-17 + 10:10:00
    sonuc:
    2026-11-17T10:10:00
    """

    tarih_metni = temizle(tarih_metni)
    saat_metni = temizle(saat_metni)

    if not tarih_metni:
        return None

    olasi_formatlar = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
    ]

    birlesik_metin = f"{tarih_metni} {saat_metni}".strip()

    for tarih_formati in olasi_formatlar:
        try:
            sonuc = datetime.strptime(
                birlesik_metin,
                tarih_formati,
            )

            return sonuc.isoformat()
        except ValueError:
            continue

    return birlesik_metin


def liste_satirlarini_oku(html, kategori, sayfa_numarasi):
    """
    Bir liste sayfasındaki ilan satırlarını okur.
    """

    soup = BeautifulSoup(html, "lxml")

    tablo = soup.find("table")

    if tablo is None:
        return []

    kayitlar = []

    for satir in tablo.find_all("tr"):
        hucreler = satir.find_all("td")

        if not hucreler:
            continue

        hucre_metinleri = [
            temizle(hucre.get_text(" ", strip=True))
            for hucre in hucreler
        ]

        detay_baglantisi = None

        for baglanti in satir.find_all("a", href=True):
            href = temizle(baglanti.get("href"))

            if "IlanDetayGoster" in href:
                detay_baglantisi = urljoin(
                    BASE_URL,
                    href,
                )
                break

        if detay_baglantisi is None:
            continue

        ilan_numarasi = ""

        for hucre_metni in hucre_metinleri:
            rakam_adayi = hucre_metni.replace(" ", "")

            if rakam_adayi.isdigit():
                ilan_numarasi = rakam_adayi
                break

        if not ilan_numarasi:
            continue

        # Araç tablosu:
        # 0 ilan no
        # 1 tarih
        # 2 saat
        # 3 satış tipi
        # 4 il
        # 5 detay

        # Gayrimenkul tablosunda fotoğraf hücresi bulunabilir.
        # Bu nedenle alanları konumdan bağımsız olarak da kontrol ediyoruz.

        sehir = None

        for hucre_metni in hucre_metinleri:
            anahtar = sehir_anahtari_olustur(
                hucre_metni
            )

            if anahtar in HEDEF_SEHIRLER:
                sehir = HEDEF_SEHIRLER[anahtar]
                break

        tarih_metni = ""
        saat_metni = ""
        satis_tipi = ""

        for hucre_metni in hucre_metinleri:
            if (
                len(hucre_metni) >= 10
                and (
                    "-" in hucre_metni
                    or "." in hucre_metni
                )
                and any(
                    karakter.isdigit()
                    for karakter in hucre_metni
                )
            ):
                if not tarih_metni:
                    tarih_metni = hucre_metni

            if ":" in hucre_metni:
                parcalar = hucre_metni.split(":")

                if len(parcalar) >= 2:
                    if not saat_metni:
                        saat_metni = hucre_metni

            kucuk_metin = turkce_kucult(
                hucre_metni
            )

            if (
                "açık artırma" in kucuk_metin
                or "acik artirma" in kucuk_metin
                or "pazarlık" in kucuk_metin
                or "pazarlik" in kucuk_metin
            ):
                satis_tipi = hucre_metni

        kayit = {
            "kaynak": "SGK",
            "kategori": kategori,
            "ilan_numarasi": ilan_numarasi,
            "sehir": sehir,
            "tarih_metni": tarih_metni,
            "saat_metni": saat_metni,
            "ihale_tarihi": tarih_ve_saat_ayristir(
                tarih_metni,
                saat_metni,
            ),
            "satis_tipi": satis_tipi,
            "detay_baglantisi": detay_baglantisi,
            "liste_sayfasi": sayfa_numarasi,
            "ham_hucreler": hucre_metinleri,
        }

        kayitlar.append(kayit)

    return kayitlar


def sonraki_sayfa_var_mi(html, kategori, sonraki_sayfa):
    """
    HTML içinde bir sonraki sayfanın bağlantısı var mı kontrol eder.
    """

    soup = BeautifulSoup(html, "lxml")

    sayfa_yolu = (
        "AracIlanlariListele"
        if kategori == "arac"
        else "GayrimenkulIlanlariListele"
    )

    beklenen_parca = (
        f"{sayfa_yolu}?sayfa={sonraki_sayfa}"
    )

    for baglanti in soup.find_all("a", href=True):
        href = temizle(baglanti.get("href"))

        if beklenen_parca in href:
            return True

    return False


def kategori_sayfalarini_tara(oturum, kategori):
    """
    Belirli kategorideki bütün sayfaları sırayla tarar.
    """

    ana_adres = LISTE_SAYFALARI[kategori]

    tum_kayitlar = []
    gorulen_ilan_numaralari = set()

    sayfa_numarasi = 1

    print()
    print("=" * 72)
    print(f"Kategori taranıyor: {kategori}")
    print("=" * 72)

    while sayfa_numarasi <= MAKSIMUM_SAYFA:
        if sayfa_numarasi == 1:
            adres = ana_adres
        else:
            adres = f"{ana_adres}?sayfa={sayfa_numarasi}"

        print(
            f"Sayfa {sayfa_numarasi} indiriliyor...",
            end=" ",
            flush=True,
        )

        html = sayfayi_indir(
            oturum=oturum,
            adres=adres,
        )

        if html is None:
            print("Başarısız.")
            break

        kayitlar = liste_satirlarini_oku(
            html=html,
            kategori=kategori,
            sayfa_numarasi=sayfa_numarasi,
        )

        print(f"{len(kayitlar)} ilan bulundu.")

        if not kayitlar:
            print("Bu sayfada ilan bulunamadı. Tarama bitti.")
            break

        yeni_kayit_sayisi = 0

        for kayit in kayitlar:
            ilan_numarasi = kayit["ilan_numarasi"]

            if ilan_numarasi in gorulen_ilan_numaralari:
                continue

            gorulen_ilan_numaralari.add(
                ilan_numarasi
            )

            tum_kayitlar.append(kayit)
            yeni_kayit_sayisi += 1

        if yeni_kayit_sayisi == 0:
            print(
                "Sayfadaki ilanların tamamı daha önce görüldü. "
                "Sonsuz döngüyü önlemek için tarama durduruldu."
            )
            break

        sonraki_sayfa = sayfa_numarasi + 1

        if not sonraki_sayfa_var_mi(
            html=html,
            kategori=kategori,
            sonraki_sayfa=sonraki_sayfa,
        ):
            print("Sonraki sayfa bağlantısı bulunamadı.")
            print("Kategori taraması tamamlandı.")
            break

        sayfa_numarasi += 1

        time.sleep(ISTEK_BEKLEME_SURESI)

    return tum_kayitlar


def hedef_sehirleri_sec(kayitlar):
    """
    Yalnızca belirlediğimiz beş şehrin ilanlarını seçer.
    """

    return [
        kayit
        for kayit in kayitlar
        if kayit.get("sehir") is not None
    ]


def sehir_ozeti_olustur(kayitlar):
    """
    Her şehirde kaç ilan bulunduğunu hesaplar.
    """

    ozet = {
        "Edirne": 0,
        "Kırklareli": 0,
        "Tekirdağ": 0,
        "Çanakkale": 0,
        "Balıkesir": 0,
    }

    for kayit in kayitlar:
        sehir = kayit.get("sehir")

        if sehir in ozet:
            ozet[sehir] += 1

    return ozet


def main():
    print("SGK hedef şehir ilan toplama testi")
    print("Veritabanında değişiklik yapılmayacak.")
    print(
        f"İstekler arasında "
        f"{ISTEK_BEKLEME_SURESI} saniye beklenecek."
    )

    CIKTI_KLASORU.mkdir(exist_ok=True)

    oturum = oturum_olustur()

    tum_kayitlar = []

    for kategori in ["arac", "gayrimenkul"]:
        kategori_kayitlari = kategori_sayfalarini_tara(
            oturum=oturum,
            kategori=kategori,
        )

        tum_kayitlar.extend(
            kategori_kayitlari
        )

    hedef_kayitlar = hedef_sehirleri_sec(
        tum_kayitlar
    )

    sehir_ozeti = sehir_ozeti_olustur(
        hedef_kayitlar
    )

    arac_sayisi = sum(
        1
        for kayit in hedef_kayitlar
        if kayit["kategori"] == "arac"
    )

    gayrimenkul_sayisi = sum(
        1
        for kayit in hedef_kayitlar
        if kayit["kategori"] == "gayrimenkul"
    )

    sonuc = {
        "tarama_zamani": datetime.now().isoformat(),
        "toplam_okunan_sgk_ilani": len(tum_kayitlar),
        "hedef_sehir_ilani": len(hedef_kayitlar),
        "hedef_arac_sayisi": arac_sayisi,
        "hedef_gayrimenkul_sayisi": gayrimenkul_sayisi,
        "sehir_ozeti": sehir_ozeti,
        "ilanlar": hedef_kayitlar,
    }

    cikti_dosyasi = (
        CIKTI_KLASORU
        / "sgk_hedef_sehir_ilanlari.json"
    )

    cikti_dosyasi.write_text(
        json.dumps(
            sonuc,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 72)
    print("TARAMA SONUCU")
    print("=" * 72)
    print(
        "SGK'da toplam okunan ilan: "
        f"{len(tum_kayitlar)}"
    )
    print(
        "Beş hedef şehirde bulunan ilan: "
        f"{len(hedef_kayitlar)}"
    )
    print(f"Araç ilanı: {arac_sayisi}")
    print(
        "Gayrimenkul ilanı: "
        f"{gayrimenkul_sayisi}"
    )

    print()
    print("Şehir dağılımı:")

    for sehir, sayi in sehir_ozeti.items():
        print(f"  {sehir}: {sayi}")

    print()
    print(f"Sonuç dosyası: {cikti_dosyasi}")

    if hedef_kayitlar:
        print()
        print("Bulunan hedef şehir ilanları:")

        for kayit in hedef_kayitlar:
            print()
            print(
                f"- [{kayit['kategori']}] "
                f"{kayit['sehir']} | "
                f"İlan No: {kayit['ilan_numarasi']}"
            )
            print(
                f"  İhale: {kayit['ihale_tarihi']}"
            )
            print(
                f"  Satış tipi: {kayit['satis_tipi']}"
            )
            print(
                f"  Detay: {kayit['detay_baglantisi']}"
            )

    print()
    print("Test tamamlandı.")
    print("Veritabanında değişiklik yapılmadı.")


if __name__ == "__main__":
    main()