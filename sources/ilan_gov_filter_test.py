import json
from pathlib import Path

from bs4 import BeautifulSoup


PROJE_KLASORU = Path(__file__).resolve().parent.parent

HTML_DOSYASI = (
    PROJE_KLASORU
    / "test_outputs"
    / "ilan_gov_tarayıcı.html"
)

JSON_DOSYASI = (
    PROJE_KLASORU
    / "test_outputs"
    / "ilan_gov_filtre_testi.json"
)


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin).replace("\xa0", " ").split()
    ).strip()


def selectleri_bul(soup):
    sonuclar = []

    for sira, select in enumerate(
        soup.find_all("select"),
        start=1,
    ):
        secenekler = []

        for option in select.find_all("option"):
            secenekler.append(
                {
                    "metin": temizle(
                        option.get_text(
                            " ",
                            strip=True,
                        )
                    ),
                    "value": temizle(
                        option.get("value")
                    ),
                    "selected": (
                        option.has_attr("selected")
                    ),
                }
            )

        sonuclar.append(
            {
                "sira": sira,
                "name": temizle(
                    select.get("name")
                ),
                "id": temizle(
                    select.get("id")
                ),
                "class": " ".join(
                    select.get("class", [])
                ),
                "secenekler": secenekler,
            }
        )

    return sonuclar


def inputlari_bul(soup):
    sonuclar = []

    for sira, alan in enumerate(
        soup.find_all("input"),
        start=1,
    ):
        sonuclar.append(
            {
                "sira": sira,
                "name": temizle(
                    alan.get("name")
                ),
                "id": temizle(
                    alan.get("id")
                ),
                "type": temizle(
                    alan.get("type")
                ),
                "value": temizle(
                    alan.get("value")
                ),
                "placeholder": temizle(
                    alan.get("placeholder")
                ),
                "class": " ".join(
                    alan.get("class", [])
                ),
            }
        )

    return sonuclar


def butonlari_bul(soup):
    sonuclar = []

    elemanlar = soup.find_all(
        ["button", "a"]
    )

    for sira, eleman in enumerate(
        elemanlar,
        start=1,
    ):
        metin = temizle(
            eleman.get_text(" ", strip=True)
        )

        baslik = temizle(
            eleman.get("title")
        )

        aria_label = temizle(
            eleman.get("aria-label")
        )

        class_metni = " ".join(
            eleman.get("class", [])
        )

        href = temizle(
            eleman.get("href")
        )

        birlesik = (
            f"{metin} {baslik} {aria_label} "
            f"{class_metni} {href}"
        ).casefold()

        aranan_ifadeler = [
            "sonraki",
            "önceki",
            "ileri",
            "geri",
            "next",
            "previous",
            "pagination",
            "page",
            "sayfa",
            "filtre",
            "arama",
            "ara",
            "uygula",
        ]

        if not any(
            ifade in birlesik
            for ifade in aranan_ifadeler
        ):
            continue

        sonuclar.append(
            {
                "sira": sira,
                "etiket": eleman.name,
                "metin": metin,
                "title": baslik,
                "aria_label": aria_label,
                "id": temizle(
                    eleman.get("id")
                ),
                "class": class_metni,
                "href": href,
                "onclick": temizle(
                    eleman.get("onclick")
                ),
            }
        )

    return sonuclar


def formlari_bul(soup):
    sonuclar = []

    for sira, form in enumerate(
        soup.find_all("form"),
        start=1,
    ):
        sonuclar.append(
            {
                "sira": sira,
                "method": temizle(
                    form.get("method", "GET")
                ).upper(),
                "action": temizle(
                    form.get("action")
                ),
                "id": temizle(
                    form.get("id")
                ),
                "class": " ".join(
                    form.get("class", [])
                ),
            }
        )

    return sonuclar


def sehir_ile_ilgili_elemanlari_bul(soup):
    sonuclar = []

    hedefler = [
        "Edirne",
        "Kırklareli",
        "Tekirdağ",
        "Çanakkale",
        "Balıkesir",
    ]

    for metin_dugumu in soup.find_all(string=True):
        metin = temizle(metin_dugumu)

        if not metin:
            continue

        if not any(
            sehir.casefold() in metin.casefold()
            for sehir in hedefler
        ):
            continue

        parent = metin_dugumu.parent

        sonuclar.append(
            {
                "metin": metin,
                "parent_etiket": (
                    parent.name
                    if parent
                    else None
                ),
                "parent_id": (
                    temizle(parent.get("id"))
                    if parent
                    else ""
                ),
                "parent_class": (
                    " ".join(
                        parent.get("class", [])
                    )
                    if parent
                    else ""
                ),
            }
        )

    return sonuclar


def main():
    print("=" * 72)
    print("ilan.gov.tr FİLTRE VE SAYFALAMA TESTİ")
    print("=" * 72)
    print("Bu test internete bağlanmaz.")

    if not HTML_DOSYASI.exists():
        print(
            "HATA: Tarayıcı HTML dosyası bulunamadı."
        )
        print(
            "Önce şu komutu çalıştır:"
        )
        print(
            "python -u sources\\"
            "ilan_gov_browser_test.py"
        )
        raise SystemExit(1)

    html = HTML_DOSYASI.read_text(
        encoding="utf-8",
        errors="replace",
    )

    soup = BeautifulSoup(
        html,
        "lxml",
    )

    selectler = selectleri_bul(soup)
    inputlar = inputlari_bul(soup)
    butonlar = butonlari_bul(soup)
    formlar = formlari_bul(soup)
    sehir_elemanlari = (
        sehir_ile_ilgili_elemanlari_bul(soup)
    )

    sonuc = {
        "select_sayisi": len(selectler),
        "input_sayisi": len(inputlar),
        "muhtemel_buton_sayisi": len(
            butonlar
        ),
        "form_sayisi": len(formlar),
        "hedef_sehir_elemani_sayisi": len(
            sehir_elemanlari
        ),
        "selectler": selectler,
        "inputlar": inputlar,
        "muhtemel_butonlar": butonlar,
        "formlar": formlar,
        "hedef_sehir_elemanlari": (
            sehir_elemanlari
        ),
    }

    JSON_DOSYASI.write_text(
        json.dumps(
            sonuc,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Select sayısı: {len(selectler)}")
    print(f"Input sayısı: {len(inputlar)}")
    print(
        "Muhtemel filtre/sayfa butonu: "
        f"{len(butonlar)}"
    )
    print(f"Form sayısı: {len(formlar)}")
    print(
        "Hedef şehirle ilgili eleman: "
        f"{len(sehir_elemanlari)}"
    )

    print()
    print("SELECT ALANLARI")
    print("-" * 72)

    for select in selectler:
        print()
        print(f"Select {select['sira']}")
        print(f"Name: {select['name']}")
        print(f"ID: {select['id']}")
        print(f"Class: {select['class']}")
        print("İlk seçenekler:")

        for secenek in select["secenekler"][:20]:
            print(
                "  "
                f"Metin={secenek['metin']} | "
                f"Value={secenek['value']}"
            )

    print()
    print("INPUT ALANLARI")
    print("-" * 72)

    for alan in inputlar:
        print(
            f"{alan['sira']}. "
            f"name={alan['name']} | "
            f"id={alan['id']} | "
            f"type={alan['type']} | "
            f"value={alan['value']} | "
            f"placeholder={alan['placeholder']} | "
            f"class={alan['class']}"
        )

    print()
    print("MUHTEMEL FİLTRE/SAYFALAMA BUTONLARI")
    print("-" * 72)

    for buton in butonlar:
        print()
        print(f"Etiket: {buton['etiket']}")
        print(f"Metin: {buton['metin']}")
        print(f"Title: {buton['title']}")
        print(
            f"Aria label: "
            f"{buton['aria_label']}"
        )
        print(f"ID: {buton['id']}")
        print(f"Class: {buton['class']}")
        print(f"Href: {buton['href']}")
        print(f"Onclick: {buton['onclick']}")

    print()
    print("FORMLAR")
    print("-" * 72)

    for form in formlar:
        print(
            f"Form {form['sira']} | "
            f"Method={form['method']} | "
            f"Action={form['action']} | "
            f"ID={form['id']} | "
            f"Class={form['class']}"
        )

    print()
    print("=" * 72)
    print("Test tamamlandı.")
    print(f"JSON: {JSON_DOSYASI}")
    print("=" * 72)


if __name__ == "__main__":
    main()