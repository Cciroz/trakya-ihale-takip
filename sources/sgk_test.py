import json
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://net.sgk.gov.tr"

SAYFALAR = {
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
    "Edirne",
    "Kırklareli",
    "Tekirdağ",
    "Çanakkale",
    "Balıkesir",
}

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"


def temizle(metin):
    """Fazla boşlukları kaldırır."""

    if metin is None:
        return ""

    return " ".join(metin.split()).strip()


def sgk_oturumu_olustur():
    """SGK sayfalarını indirecek HTTP oturumunu oluşturur."""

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


def sayfayi_indir(oturum, kategori, adres):
    """Bir SGK liste sayfasını indirir ve yerel dosyaya kaydeder."""

    print()
    print("=" * 70)
    print(f"Kategori: {kategori}")
    print(f"Adres: {adres}")
    print("Sayfa indiriliyor...")

    try:
        cevap = oturum.get(
            adres,
            timeout=30,
            allow_redirects=True,
        )
    except requests.RequestException as hata:
        print(f"BAĞLANTI HATASI: {hata}")
        return None

    print(f"HTTP durum kodu: {cevap.status_code}")
    print(f"Son adres: {cevap.url}")
    print(f"İndirilen veri: {len(cevap.content):,} bayt")

    if cevap.status_code != 200:
        print("Sayfa başarılı şekilde indirilemedi.")
        return None

    if not cevap.encoding:
        cevap.encoding = "utf-8"

    html = cevap.text

    CIKTI_KLASORU.mkdir(exist_ok=True)

    html_dosyasi = CIKTI_KLASORU / f"sgk_{kategori}.html"

    html_dosyasi.write_text(
        html,
        encoding="utf-8",
    )

    print(f"HTML kaydedildi: {html_dosyasi}")

    return html


def satirlari_oku(html, kategori):
    """SGK tablosundaki muhtemel ilan satırlarını okur."""

    soup = BeautifulSoup(html, "lxml")

    sayfa_basligi = temizle(
        soup.title.get_text(" ", strip=True)
        if soup.title
        else ""
    )

    print(f"Sayfa başlığı: {sayfa_basligi}")

    captcha_kelimesi = temizle(
        soup.get_text(" ", strip=True)
    ).casefold()

    if "captcha" in captcha_kelimesi:
        print("UYARI: Sayfada CAPTCHA ifadesi görüldü.")
        print("Test durduruldu.")
        return []

    tablolar = soup.find_all("table")

    print(f"Bulunan tablo sayısı: {len(tablolar)}")

    tum_kayitlar = []

    for tablo_numarasi, tablo in enumerate(tablolar, start=1):
        satirlar = tablo.find_all("tr")

        print(
            f"Tablo {tablo_numarasi}: "
            f"{len(satirlar)} satır bulundu."
        )

        for satir in satirlar:
            hucreler = [
                temizle(hucre.get_text(" ", strip=True))
                for hucre in satir.find_all(["td", "th"])
            ]

            if not hucreler:
                continue

            ilan_numarasi = ""

            for hucre in hucreler:
                sadece_rakam = hucre.replace(" ", "")

                if sadece_rakam.isdigit():
                    ilan_numarasi = sadece_rakam
                    break

            detay_baglantisi = None

            for baglanti in satir.find_all("a", href=True):
                href = temizle(baglanti.get("href"))

                if (
                    "DetayGoster" in href
                    or "IlanDetay" in href
                ):
                    detay_baglantisi = urljoin(
                        BASE_URL,
                        href,
                    )
                    break

            if not ilan_numarasi or not detay_baglantisi:
                continue

            kayit = {
                "kategori": kategori,
                "ilan_numarasi": ilan_numarasi,
                "hucreler": hucreler,
                "detay_baglantisi": detay_baglantisi,
            }

            tum_kayitlar.append(kayit)

    return tum_kayitlar


def hedef_sehir_kayitlarini_bul(kayitlar):
    """Yalnızca takip ettiğimiz beş şehrin kayıtlarını seçer."""

    hedef_kayitlar = []

    for kayit in kayitlar:
        birlesik_metin = " ".join(
            kayit["hucreler"]
        ).casefold()

        eslesen_sehir = None

        for sehir in HEDEF_SEHIRLER:
            if sehir.casefold() in birlesik_metin:
                eslesen_sehir = sehir
                break

        if eslesen_sehir:
            yeni_kayit = kayit.copy()
            yeni_kayit["sehir"] = eslesen_sehir
            hedef_kayitlar.append(yeni_kayit)

    return hedef_kayitlar


def kayitlari_goster(kayitlar, baslik, sinir=10):
    """Bulunan kayıtları terminalde okunabilir şekilde gösterir."""

    print()
    print("-" * 70)
    print(baslik)
    print(f"Toplam kayıt: {len(kayitlar)}")
    print("-" * 70)

    for sira, kayit in enumerate(kayitlar[:sinir], start=1):
        print()
        print(f"{sira}. kayıt")
        print(f"Kategori: {kayit['kategori']}")
        print(f"İlan numarası: {kayit['ilan_numarasi']}")

        if kayit.get("sehir"):
            print(f"Şehir: {kayit['sehir']}")

        print("Tablo hücreleri:")

        for hucre_sirasi, hucre in enumerate(
            kayit["hucreler"],
            start=1,
        ):
            print(f"  {hucre_sirasi}: {hucre}")

        print(
            "Detay bağlantısı: "
            f"{kayit['detay_baglantisi']}"
        )


def json_kaydet(kayitlar):
    """Bulunan kayıtları incelemek için JSON dosyasına kaydeder."""

    CIKTI_KLASORU.mkdir(exist_ok=True)

    json_dosyasi = CIKTI_KLASORU / "sgk_liste_testi.json"

    json_dosyasi.write_text(
        json.dumps(
            kayitlar,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print(f"JSON çıktısı kaydedildi: {json_dosyasi}")


def main():
    print("SGK İcra Satış İlanları bağlantı testi")
    print("Bu test veritabanında değişiklik yapmaz.")

    oturum = sgk_oturumu_olustur()

    tum_kayitlar = []

    for kategori, adres in SAYFALAR.items():
        html = sayfayi_indir(
            oturum=oturum,
            kategori=kategori,
            adres=adres,
        )

        if html is None:
            continue

        kayitlar = satirlari_oku(
            html=html,
            kategori=kategori,
        )

        print(
            f"{kategori} sayfasında okunabilen "
            f"ilan sayısı: {len(kayitlar)}"
        )

        tum_kayitlar.extend(kayitlar)

    if not tum_kayitlar:
        print()
        print("Hiçbir ilan satırı okunamadı.")
        print(
            "Kaydedilen HTML dosyalarını incelememiz gerekiyor."
        )
        sys.exit(1)

    hedef_kayitlar = hedef_sehir_kayitlarini_bul(
        tum_kayitlar
    )

    kayitlari_goster(
        kayitlar=tum_kayitlar,
        baslik="İlk okunan SGK kayıtları",
        sinir=5,
    )

    kayitlari_goster(
        kayitlar=hedef_kayitlar,
        baslik="Beş hedef şehirde bulunan kayıtlar",
        sinir=20,
    )

    json_kaydet(
        {
            "toplam_okunan_kayit": len(tum_kayitlar),
            "hedef_sehir_kayit_sayisi": len(hedef_kayitlar),
            "hedef_sehir_kayitlari": hedef_kayitlar,
            "ilk_20_kayit": tum_kayitlar[:20],
        }
    )

    print()
    print("=" * 70)
    print("Test tamamlandı.")
    print("Veritabanında hiçbir değişiklik yapılmadı.")
    print("=" * 70)


if __name__ == "__main__":
    main()