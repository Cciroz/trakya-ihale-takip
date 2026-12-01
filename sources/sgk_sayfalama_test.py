import json
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup


BASE_URL = "https://net.sgk.gov.tr"

PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

HTML_DOSYALARI = {
    "arac": CIKTI_KLASORU / "sgk_arac.html",
    "gayrimenkul": CIKTI_KLASORU / "sgk_gayrimenkul.html",
}


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(metin.split()).strip()


def sayfalama_baglantisi_mi(metin, href):
    """
    Bir bağlantının sayfalama bağlantısı olma ihtimalini kontrol eder.
    """

    metin = temizle(metin)
    href = temizle(href)

    if not href:
        return False

    sayfalama_ifadeleri = [
        "page",
        "sayfa",
        "pagination",
        "listele",
    ]

    href_kucuk = href.casefold()

    if metin.isdigit():
        return True

    if metin in {">", ">>", "›", "»", "Sonraki", "İleri"}:
        return True

    return any(
        ifade in href_kucuk
        for ifade in sayfalama_ifadeleri
    )


def form_bilgilerini_bul(soup):
    """
    Sayfadaki formların adres, yöntem ve alan bilgilerini çıkarır.
    """

    formlar = []

    for sira, form in enumerate(soup.find_all("form"), start=1):
        form_bilgisi = {
            "sira": sira,
            "id": temizle(form.get("id")),
            "class": " ".join(form.get("class", [])),
            "method": temizle(
                form.get("method", "GET")
            ).upper(),
            "action": urljoin(
                BASE_URL,
                temizle(form.get("action")),
            ),
            "alanlar": [],
        }

        for alan in form.find_all(
            ["input", "select", "button", "textarea"]
        ):
            alan_bilgisi = {
                "etiket": alan.name,
                "name": temizle(alan.get("name")),
                "id": temizle(alan.get("id")),
                "type": temizle(alan.get("type")),
                "value": temizle(alan.get("value")),
                "metin": temizle(
                    alan.get_text(" ", strip=True)
                ),
            }

            form_bilgisi["alanlar"].append(alan_bilgisi)

        formlar.append(form_bilgisi)

    return formlar


def script_bilgilerini_bul(soup):
    """
    Sayfalama için kullanılan olası JavaScript ifadelerini arar.
    """

    bulunan_ifadeler = []

    aranan_kelimeler = [
        "page",
        "sayfa",
        "pagination",
        "datatable",
        "pagenumber",
        "currentpage",
    ]

    for script in soup.find_all("script"):
        script_metni = script.string or script.get_text(
            " ",
            strip=True,
        )

        if not script_metni:
            continue

        script_kucuk = script_metni.casefold()

        if any(
            kelime in script_kucuk
            for kelime in aranan_kelimeler
        ):
            ozet = temizle(script_metni)

            if len(ozet) > 1000:
                ozet = ozet[:1000] + "..."

            bulunan_ifadeler.append(ozet)

    return bulunan_ifadeler


def dosyayi_incele(kategori, dosya_yolu):
    print()
    print("=" * 80)
    print(f"Kategori: {kategori}")
    print(f"Dosya: {dosya_yolu}")
    print("=" * 80)

    if not dosya_yolu.exists():
        print("HATA: HTML dosyası bulunamadı.")
        return None

    html = dosya_yolu.read_text(
        encoding="utf-8",
        errors="replace",
    )

    soup = BeautifulSoup(html, "lxml")

    tum_baglantilar = []
    sayfalama_baglantilari = []

    for baglanti in soup.find_all("a", href=True):
        metin = temizle(
            baglanti.get_text(" ", strip=True)
        )

        href = temizle(baglanti.get("href"))

        tam_adres = urljoin(BASE_URL, href)

        kayit = {
            "metin": metin,
            "href": href,
            "tam_adres": tam_adres,
            "class": " ".join(
                baglanti.get("class", [])
            ),
            "id": temizle(
                baglanti.get("id")
            ),
            "onclick": temizle(
                baglanti.get("onclick")
            ),
        }

        tum_baglantilar.append(kayit)

        if sayfalama_baglantisi_mi(metin, href):
            sayfalama_baglantilari.append(kayit)

    formlar = form_bilgilerini_bul(soup)
    script_ifadeleri = script_bilgilerini_bul(soup)

    print(f"Toplam bağlantı: {len(tum_baglantilar)}")
    print(
        "Muhtemel sayfalama bağlantısı: "
        f"{len(sayfalama_baglantilari)}"
    )
    print(f"Form sayısı: {len(formlar)}")
    print(
        "Sayfalamayla ilgili script sayısı: "
        f"{len(script_ifadeleri)}"
    )

    print()
    print("MUHTEMEL SAYFALAMA BAĞLANTILARI")
    print("-" * 80)

    if not sayfalama_baglantilari:
        print("Doğrudan sayfalama bağlantısı bulunamadı.")
    else:
        for sira, kayit in enumerate(
            sayfalama_baglantilari,
            start=1,
        ):
            print()
            print(f"{sira}. bağlantı")
            print(f"Metin: {kayit['metin']}")
            print(f"Href: {kayit['href']}")
            print(f"Tam adres: {kayit['tam_adres']}")
            print(f"Class: {kayit['class']}")
            print(f"ID: {kayit['id']}")
            print(f"Onclick: {kayit['onclick']}")

    print()
    print("SAYFADAKİ FORMLAR")
    print("-" * 80)

    for form in formlar:
        print()
        print(f"Form {form['sira']}")
        print(f"ID: {form['id']}")
        print(f"Class: {form['class']}")
        print(f"Method: {form['method']}")
        print(f"Action: {form['action']}")
        print("Alanlar:")

        for alan in form["alanlar"]:
            print(
                "  "
                f"{alan['etiket']} | "
                f"name={alan['name']} | "
                f"id={alan['id']} | "
                f"type={alan['type']} | "
                f"value={alan['value']} | "
                f"metin={alan['metin']}"
            )

    print()
    print("SAYFALAMAYLA İLGİLİ JAVASCRIPT ÖZETLERİ")
    print("-" * 80)

    if not script_ifadeleri:
        print("İlgili JavaScript ifadesi bulunamadı.")
    else:
        for sira, script in enumerate(
            script_ifadeleri,
            start=1,
        ):
            print()
            print(f"Script {sira}:")
            print(script)

    return {
        "kategori": kategori,
        "toplam_baglanti": len(tum_baglantilar),
        "sayfalama_baglantilari": sayfalama_baglantilari,
        "formlar": formlar,
        "script_ifadeleri": script_ifadeleri,
    }


def main():
    print("SGK sayfalama yapısı testi")
    print("Bu test internete bağlanmaz.")
    print("Daha önce indirilen HTML dosyalarını inceler.")

    sonuclar = {}

    for kategori, dosya_yolu in HTML_DOSYALARI.items():
        sonuc = dosyayi_incele(
            kategori=kategori,
            dosya_yolu=dosya_yolu,
        )

        sonuclar[kategori] = sonuc

    cikti_dosyasi = (
        CIKTI_KLASORU
        / "sgk_sayfalama_testi.json"
    )

    cikti_dosyasi.write_text(
        json.dumps(
            sonuclar,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 80)
    print("Test tamamlandı.")
    print(f"Sonuç dosyası: {cikti_dosyasi}")
    print("=" * 80)


if __name__ == "__main__":
    main()