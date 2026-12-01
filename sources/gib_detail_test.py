import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright


PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

GIRDI_DOSYASI = (
    CIKTI_KLASORU
    / "gib_tekirdag_liste.json"
)

JSON_DOSYASI = (
    CIKTI_KLASORU
    / "gib_tekirdag_ilk_detay.json"
)

HTML_DOSYASI = (
    CIKTI_KLASORU
    / "gib_tekirdag_ilk_detay.html"
)

EKRAN_GORUNTUSU = (
    CIKTI_KLASORU
    / "gib_tekirdag_ilk_detay.png"
)


def temizle(metin):
    if metin is None:
        return ""

    return " ".join(
        str(metin)
        .replace("\xa0", " ")
        .split()
    ).strip()


def anahtar_normalize(metin):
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

    return re.sub(
        r"[^a-z0-9]+",
        " ",
        metin,
    ).strip()


def ilk_ilani_oku():
    if not GIRDI_DOSYASI.exists():
        raise FileNotFoundError(
            "Tekirdağ liste dosyası bulunamadı:\n"
            f"{GIRDI_DOSYASI}\n\n"
            "Önce şu komutu çalıştır:\n"
            "python -u sources\\gib_city_test.py"
        )

    veri = json.loads(
        GIRDI_DOSYASI.read_text(
            encoding="utf-8",
        )
    )

    ilanlar = veri.get(
        "ilanlar",
        [],
    )

    if not ilanlar:
        raise ValueError(
            "Tekirdağ için ilan bulunamadı."
        )

    return ilanlar[0]


def alan_ciftlerini_oku(sayfa):
    script = """
    () => {
        const sonuclar = [];

        const ekle = (etiket, deger) => {
            etiket = (etiket || "").trim();
            deger = (deger || "").trim();

            if (!etiket || !deger) {
                return;
            }

            if (etiket.length > 180) {
                return;
            }

            sonuclar.push({
                etiket,
                deger
            });
        };

        document
            .querySelectorAll("tr")
            .forEach(satir => {
                const hucreler = Array.from(
                    satir.querySelectorAll(
                        ":scope > th, :scope > td"
                    )
                );

                if (hucreler.length < 2) {
                    return;
                }

                for (
                    let i = 0;
                    i < hucreler.length - 1;
                    i += 2
                ) {
                    ekle(
                        hucreler[i].innerText,
                        hucreler[i + 1].innerText
                    );
                }
            });

        document
            .querySelectorAll("dt")
            .forEach(dt => {
                const dd = dt.nextElementSibling;

                if (
                    dd
                    && dd.tagName === "DD"
                ) {
                    ekle(
                        dt.innerText,
                        dd.innerText
                    );
                }
            });

        document
            .querySelectorAll(
                "label, strong, b"
            )
            .forEach(etiket => {
                const sonraki =
                    etiket.nextElementSibling;

                if (sonraki) {
                    ekle(
                        etiket.innerText,
                        sonraki.innerText
                    );
                }
            });

        document
            .querySelectorAll(
                ".MuiGrid-container, "
                + ".MuiBox-root, "
                + ".detail-row, "
                + ".detail-item"
            )
            .forEach(kutu => {
                const cocuklar =
                    Array.from(kutu.children);

                if (cocuklar.length !== 2) {
                    return;
                }

                const ilk =
                    cocuklar[0].innerText || "";

                const ikinci =
                    cocuklar[1].innerText || "";

                if (
                    ilk.length <= 180
                    && ikinci.length <= 1000
                ) {
                    ekle(
                        ilk,
                        ikinci
                    );
                }
            });

        return sonuclar;
    }
    """

    bulunanlar = sayfa.evaluate(
        script
    )

    alanlar = {}

    for kayit in bulunanlar:
        etiket = temizle(
            kayit.get("etiket")
        ).rstrip(":")

        deger = temizle(
            kayit.get("deger")
        )

        if not etiket or not deger:
            continue

        anahtar = anahtar_normalize(
            etiket
        )

        if (
            anahtar
            and anahtar not in alanlar
        ):
            alanlar[anahtar] = {
                "orijinal_etiket": etiket,
                "deger": deger,
            }

    return alanlar


def alan_bul(alanlar, adlar):
    normalize_adlar = [
        anahtar_normalize(ad)
        for ad in adlar
    ]

    for ad in normalize_adlar:
        if ad in alanlar:
            return alanlar[ad]["deger"]

    for alan_adi, bilgi in alanlar.items():
        for ad in normalize_adlar:
            if (
                ad in alan_adi
                or alan_adi in ad
            ):
                return bilgi["deger"]

    return None


def metinden_bedel_bul(metin):
    desenler = [
        (
            r"Satışa\s+Esas\s+Bedel"
            r"\s*:?\s*₺?\s*"
            r"([\d.]+,\d{2})"
        ),
        (
            r"Satış\s+Bedeli"
            r"\s*:?\s*₺?\s*"
            r"([\d.]+,\d{2})"
        ),
        (
            r"Muhammen\s+Bedel"
            r"\s*:?\s*₺?\s*"
            r"([\d.]+,\d{2})"
        ),
    ]

    for desen in desenler:
        eslesme = re.search(
            desen,
            metin,
            flags=re.IGNORECASE,
        )

        if eslesme:
            return (
                eslesme.group(1)
                + " TL"
            )

    return None


def metinden_tarihleri_bul(metin):
    tarihler = {
        "birinci": None,
        "ikinci": None,
    }

    birinci = re.search(
        r"1\.\s*İhale\s*Tarihi"
        r"\s*:?\s*"
        r"(\d{1,2}\.\d{1,2}\.\d{4}"
        r"(?:\s+\d{1,2}:\d{2})?)",
        metin,
        flags=re.IGNORECASE,
    )

    ikinci = re.search(
        r"2\.\s*İhale\s*Tarihi"
        r"\s*:?\s*"
        r"(\d{1,2}\.\d{1,2}\.\d{4}"
        r"(?:\s+\d{1,2}:\d{2})?)",
        metin,
        flags=re.IGNORECASE,
    )

    if birinci:
        tarihler["birinci"] = temizle(
            birinci.group(1)
        )

    if ikinci:
        tarihler["ikinci"] = temizle(
            ikinci.group(1)
        )

    return tarihler


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    liste_kaydi = ilk_ilani_oku()

    print("=" * 72)
    print("GİB İLK DETAY SAYFASI TESTİ")
    print("=" * 72)
    print(
        f"İlan numarası: "
        f"{liste_kaydi['ilan_numarasi']}"
    )
    print(
        f"Adres: {liste_kaydi['adres']}"
    )
    print(
        "Veritabanında değişiklik yapılmayacak."
    )

    with sync_playwright() as playwright:
        tarayici = playwright.chromium.launch(
            headless=False,
        )

        baglam = tarayici.new_context(
            locale="tr-TR",
            timezone_id="Europe/Istanbul",
            viewport={
                "width": 1440,
                "height": 1000,
            },
        )

        sayfa = baglam.new_page()

        try:
            cevap = sayfa.goto(
                liste_kaydi["adres"],
                wait_until="domcontentloaded",
                timeout=60000,
            )

            if cevap is not None:
                print(
                    f"HTTP kodu: "
                    f"{cevap.status}"
                )

            sayfa.wait_for_timeout(10000)

            html = sayfa.content()

            body_metni = temizle(
                sayfa.locator(
                    "body"
                ).inner_text(
                    timeout=10000
                )
            )

            HTML_DOSYASI.write_text(
                html,
                encoding="utf-8",
            )

            sayfa.screenshot(
                path=str(EKRAN_GORUNTUSU),
                full_page=True,
            )

            alanlar = alan_ciftlerini_oku(
                sayfa
            )

            baslik = None

            for secici in [
                "h1",
                "h2",
                "h3",
                ".MuiTypography-h4",
                ".MuiTypography-h5",
            ]:
                adaylar = sayfa.locator(
                    f"{secici}:visible"
                )

                for sira in range(
                    adaylar.count()
                ):
                    metin = temizle(
                        adaylar.nth(
                            sira
                        ).inner_text(
                            timeout=2000
                        )
                    )

                    if len(metin) >= 8:
                        baslik = metin
                        break

                if baslik:
                    break

            kurum = alan_bul(
                alanlar,
                [
                    "Vergi Dairesi",
                    "İlanı Veren Birim",
                    "Satış Birimi",
                    "Kurum",
                ],
            )

            bedel = alan_bul(
                alanlar,
                [
                    "Satışa Esas Bedel",
                    "Satış Bedeli",
                    "Muhammen Bedel",
                ],
            )

            if not bedel:
                bedel = metinden_bedel_bul(
                    body_metni
                )

            birinci_tarih = alan_bul(
                alanlar,
                [
                    "1. İhale Tarihi",
                    "Birinci İhale Tarihi",
                ],
            )

            ikinci_tarih = alan_bul(
                alanlar,
                [
                    "2. İhale Tarihi",
                    "İkinci İhale Tarihi",
                ],
            )

            metin_tarihleri = (
                metinden_tarihleri_bul(
                    body_metni
                )
            )

            if not birinci_tarih:
                birinci_tarih = (
                    metin_tarihleri[
                        "birinci"
                    ]
                )

            if not ikinci_tarih:
                ikinci_tarih = (
                    metin_tarihleri[
                        "ikinci"
                    ]
                )

            sonuc = {
                "ilan_numarasi": (
                    liste_kaydi[
                        "ilan_numarasi"
                    ]
                ),
                "adres": (
                    liste_kaydi["adres"]
                ),
                "kart_metni": (
                    liste_kaydi[
                        "kart_metni"
                    ]
                ),
                "baslik": baslik,
                "kurum": kurum,
                "bedel": bedel,
                "birinci_ihale_tarihi": (
                    birinci_tarih
                ),
                "ikinci_ihale_tarihi": (
                    ikinci_tarih
                ),
                "tum_okunan_alanlar": (
                    alanlar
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

            print()
            print("=" * 72)
            print("DETAY TESTİ SONUCU")
            print("=" * 72)
            print(f"Başlık: {baslik}")
            print(f"Kurum: {kurum}")
            print(f"Bedel: {bedel}")
            print(
                f"1. ihale: "
                f"{birinci_tarih}"
            )
            print(
                f"2. ihale: "
                f"{ikinci_tarih}"
            )
            print(
                f"Okunan alan sayısı: "
                f"{len(alanlar)}"
            )
            print(f"JSON: {JSON_DOSYASI}")

            input(
                "\nTarayıcıyı kapatmak için "
                "Enter'a bas..."
            )

        finally:
            tarayici.close()


if __name__ == "__main__":
    main()