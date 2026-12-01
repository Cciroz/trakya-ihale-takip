import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)
from playwright.sync_api import sync_playwright


PROJE_KLASORU = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE_KLASORU / "test_outputs"

GIRDI_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tekirdag_otomobil.json"
)

CIKTI_DOSYASI = (
    CIKTI_KLASORU
    / "ilan_gov_tekirdag_detaylari.json"
)

HATA_KLASORU = (
    CIKTI_KLASORU
    / "ilan_gov_detay_hatalari"
)


def temizle(metin):
    """
    Metindeki gereksiz boşlukları temizler.
    """

    if metin is None:
        return ""

    return " ".join(
        str(metin)
        .replace("\xa0", " ")
        .split()
    ).strip()


def anahtar_normalize(metin):
    """
    Alan adlarını karşılaştırmak için
    Türkçe karakterlerden bağımsız hale getirir.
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
    Türkçe para metnini sayısal metne çevirir.

    Örnek:
    1.250.000,00 TL -> 1250000.00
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
        temiz_metin = temiz_metin.replace(
            ".",
            "",
        )

        temiz_metin = temiz_metin.replace(
            ",",
            ".",
        )

    elif temiz_metin.count(".") > 1:
        temiz_metin = temiz_metin.replace(
            ".",
            "",
        )

    try:
        return str(
            Decimal(temiz_metin)
        )

    except InvalidOperation:
        return None


def tarih_ayristir(metin):
    """
    Tarih ve saat metnini ISO biçimine dönüştürür.

    Saat gerçekten bulunamadıysa yalnızca tarihi kullanır.
    Saat varsa mutlaka korur.
    """

    if not metin:
        return None

    metin = temizle(metin)

    # 10.30 biçimindeki saati 10:30 yap.
    metin = re.sub(
        r"(?<=\s)(\d{1,2})\.(\d{2})"
        r"(?=\s|$)",
        r"\1:\2",
        metin,
    )

    eslesme = re.search(
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})"
        r"(?:.{0,30}?"
        r"(\d{1,2}:\d{2}(?::\d{2})?))?",
        metin,
        flags=re.IGNORECASE,
    )

    if not eslesme:
        return None

    tarih_metni = temizle(
        eslesme.group(1)
    )

    saat_metni = temizle(
        eslesme.group(2)
    )

    if saat_metni:
        birlesik = (
            f"{tarih_metni} {saat_metni}"
        )
    else:
        birlesik = tarih_metni

    formatlar = [
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d.%m.%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
    ]

    for tarih_formati in formatlar:
        try:
            return datetime.strptime(
                birlesik,
                tarih_formati,
            ).isoformat()

        except ValueError:
            continue

    return None


def icra_birimini_ayikla(metin):
    """
    Uzun açıklamanın içinden yalnızca icra dairesi,
    icra müdürlüğü veya satış memurluğu adını çıkarır.
    """

    if not metin:
        return None

    metin = temizle(metin)

    desenler = [
        (
            r"((?:T\.?\s*C\.?\s*)?"
            r"[A-ZÇĞİÖŞÜ0-9][^.;,\n]{1,100}?"
            r"\s+\d*\.?\s*İcra\s+Dairesi)"
        ),
        (
            r"((?:T\.?\s*C\.?\s*)?"
            r"[A-ZÇĞİÖŞÜ0-9][^.;,\n]{1,100}?"
            r"\s+\d*\.?\s*İcra\s+Müdürlüğü)"
        ),
        (
            r"((?:T\.?\s*C\.?\s*)?"
            r"[A-ZÇĞİÖŞÜ0-9][^.;,\n]{1,120}?"
            r"\s+Satış\s+Memurluğu)"
        ),
        (
            r"((?:T\.?\s*C\.?\s*)?"
            r"[A-ZÇĞİÖŞÜ0-9][^.;,\n]{1,120}?"
            r"\s+Sulh\s+Hukuk\s+Mahkemesi)"
        ),
    ]

    for desen in desenler:
        eslesme = re.search(
            desen,
            metin,
            flags=re.IGNORECASE,
        )

        if not eslesme:
            continue

        kurum = temizle(
            eslesme.group(1)
        )

        kurum = re.sub(
            r"^T\.?\s*C\.?\s*",
            "",
            kurum,
            flags=re.IGNORECASE,
        )

        kurum = kurum.strip(
            " -–—,:;"
        )

        if len(kurum) <= 150:
            return kurum

    metin_kucuk = metin.casefold()

    kurum_ifadeleri = [
        "icra dairesi",
        "icra müdürlüğü",
        "satış memurluğu",
        "sulh hukuk mahkemesi",
    ]

    if (
        len(metin) <= 150
        and any(
            ifade in metin_kucuk
            for ifade in kurum_ifadeleri
        )
    ):
        return metin

    return None


def para_metni_bul(metin):
    """
    Muhammen bedeli, yanında TL işareti olmasa da bulur.

    Örnekler:
    Muhammen Bedel: 850.000,00 TL
    Muhammen Bedeli 850.000,00
    Muhammen Kıymeti: 1200000
    """

    if not metin:
        return None

    metin = temizle(metin)

    etiketler = [
        "Muhammen Bedel",
        "Muhammen Bedeli",
        "Muhammen Kıymet",
        "Muhammen Kıymeti",
        "Takdir Edilen Kıymet",
        "Takdir Edilen Değer",
        "Satışa Esas Bedel",
        "Satışa Esas Bedeli",
        "Aracın Kıymeti",
        "Taşınırın Kıymeti",
    ]

    # 850.000,00 veya 850000 gibi parasal değerleri yakalar.
    para_deseni = (
        r"("
        r"(?:\d{1,3}(?:[.\s]\d{3})+|\d{4,})"
        r"(?:,\d{1,2})?"
        r"(?:\s*(?:TL|₺))?"
        r")"
    )

    for etiket in etiketler:
        desen = re.compile(
            rf"{re.escape(etiket)}"
            rf"\s*:?\s*"
            rf".{{0,120}}?"
            rf"{para_deseni}",
            flags=re.IGNORECASE | re.DOTALL,
        )

        eslesme = desen.search(metin)

        if not eslesme:
            continue

        bulunan = temizle(
            eslesme.group(1)
        )

        # Tarih veya ilan numarasını bedel sanmasını engelle.
        sadece_rakam = re.sub(
            r"[^\d]",
            "",
            bulunan,
        )

        if len(sadece_rakam) < 4:
            continue

        if not re.search(
            r"(?:TL|₺)$",
            bulunan,
            flags=re.IGNORECASE,
        ):
            bulunan = f"{bulunan} TL"

        return bulunan

    return None

def satis_tarihlerini_bul(metin):
    """
    İlan metnindeki birinci ve ikinci satış/ihale
    tarihlerini saatleriyle birlikte bulur.

    Desteklenen örnekler:
    20.11.2026 10:30
    20/11/2026 10:30
    20-11-2026 Saat 10:30
    20.11.2026 - 10:30
    """

    sonuc = {
        "ilk": None,
        "ikinci": None,
    }

    if not metin:
        return sonuc

    metin = temizle(metin)

    tarih = (
        r"\d{1,2}[./-]\d{1,2}[./-]\d{4}"
    )

    saat = (
        r"\d{1,2}[:.]\d{2}"
        r"(?::\d{2})?"
    )

    # Tarih ile saatin arasında "Saat", "-", "/", boşluk
    # veya farklı açıklamalar bulunabilir.
    tarih_saat_deseni = re.compile(
        rf"({tarih})"
        rf"(?:\s*[-–—,/]\s*|\s+)"
        rf"(?:Saat\s*:?\s*)?"
        rf"({saat})",
        flags=re.IGNORECASE,
    )

    bulunan_tarih_saatler = []

    for eslesme in tarih_saat_deseni.finditer(
        metin
    ):
        tarih_metni = temizle(
            eslesme.group(1)
        )

        saat_metni = temizle(
            eslesme.group(2)
        ).replace(".", ":")

        birlesik = (
            f"{tarih_metni} {saat_metni}"
        )

        if birlesik not in bulunan_tarih_saatler:
            bulunan_tarih_saatler.append(
                birlesik
            )

    ilk_etiketler = [
        "1. Satış Tarihi",
        "1.Satış Tarihi",
        "Birinci Satış Tarihi",
        "İlk Satış Tarihi",
        "1. İhale Tarihi",
        "1.İhale Tarihi",
        "Birinci İhale Tarihi",
        "1. Artırma Tarihi",
        "1.Artırma Tarihi",
        "Birinci Artırma Tarihi",
        "Birinci Artırma Başlangıç Tarihi",
        "1. Artırma Başlangıç Tarihi",
    ]

    ikinci_etiketler = [
        "2. Satış Tarihi",
        "2.Satış Tarihi",
        "İkinci Satış Tarihi",
        "2. İhale Tarihi",
        "2.İhale Tarihi",
        "İkinci İhale Tarihi",
        "2. Artırma Tarihi",
        "2.Artırma Tarihi",
        "İkinci Artırma Tarihi",
        "İkinci Artırma Başlangıç Tarihi",
        "2. Artırma Başlangıç Tarihi",
    ]

    def etiketten_tarih_saat_bul(
        etiketler
    ):
        for etiket in etiketler:
            desen = re.compile(
                rf"{re.escape(etiket)}"
                rf".{{0,100}}?"
                rf"({tarih})"
                rf".{{0,50}}?"
                rf"(?:Saat\s*:?\s*)?"
                rf"({saat})",
                flags=(
                    re.IGNORECASE
                    | re.DOTALL
                ),
            )

            eslesme = desen.search(
                metin
            )

            if not eslesme:
                continue

            tarih_metni = temizle(
                eslesme.group(1)
            )

            saat_metni = temizle(
                eslesme.group(2)
            ).replace(".", ":")

            return (
                f"{tarih_metni} "
                f"{saat_metni}"
            )

        return None

    sonuc["ilk"] = (
        etiketten_tarih_saat_bul(
            ilk_etiketler
        )
    )

    sonuc["ikinci"] = (
        etiketten_tarih_saat_bul(
            ikinci_etiketler
        )
    )

    # Etiketlerle bulunamazsa metindeki ilk iki benzersiz
    # tarih-saat değerini kullan.
    if (
        not sonuc["ilk"]
        and bulunan_tarih_saatler
    ):
        sonuc["ilk"] = (
            bulunan_tarih_saatler[0]
        )

    if (
        not sonuc["ikinci"]
        and len(bulunan_tarih_saatler) >= 2
    ):
        sonuc["ikinci"] = (
            bulunan_tarih_saatler[1]
        )

    return sonuc

def giris_verisini_oku():
    """
    Tekirdağ otomobil sonuç dosyasını okur.
    """

    if not GIRDI_DOSYASI.exists():
        raise FileNotFoundError(
            "Tekirdağ otomobil sonuç dosyası "
            "bulunamadı:\n"
            f"{GIRDI_DOSYASI}\n\n"
            "Önce şu komutu çalıştır:\n"
            "python -u sources\\"
            "ilan_gov_vehicle_filter_test.py"
        )

    veri = json.loads(
        GIRDI_DOSYASI.read_text(
            encoding="utf-8",
        )
    )

    secili_sehir = temizle(
        veri.get("secili_sehir_metni")
    )

    if "tekirdağ".casefold() not in (
        secili_sehir.casefold()
    ):
        raise ValueError(
            "Girdi dosyasında Tekirdağ "
            "filtresi doğrulanmamış.\n"
            f"Okunan şehir: {secili_sehir}"
        )

    return veri.get("ilanlar", [])


def metin_icerisinden_bul(
    tam_metin,
    olasi_etiketler,
):
    """
    Düz metinden 'Etiket: Değer' biçimindeki
    bilgiyi bulmaya çalışır.
    """

    if not tam_metin:
        return None

    for etiket in olasi_etiketler:
        desen = re.compile(
            rf"{re.escape(etiket)}"
            rf"\s*:?\s*([^\n\r]+)",
            re.IGNORECASE,
        )

        eslesme = desen.search(
            tam_metin
        )

        if not eslesme:
            continue

        deger = temizle(
            eslesme.group(1)
        )

        if deger:
            return deger

    return None


def alan_ciftlerini_oku(sayfa):
    """
    HTML içindeki tablo, açıklama listesi ve
    etiket-değer çiftlerini okur.
    """

    alanlar = {}

    script = """
    () => {
        const results = [];

        const addPair = (label, value) => {
            label = (label || "").trim();
            value = (value || "").trim();

            if (!label || !value) {
                return;
            }

            if (label.length > 150) {
                return;
            }

            results.push({
                label: label,
                value: value
            });
        };

        document
            .querySelectorAll("tr")
            .forEach(row => {
                const cells = Array.from(
                    row.querySelectorAll(
                        ":scope > th, :scope > td"
                    )
                );

                if (cells.length < 2) {
                    return;
                }

                for (
                    let index = 0;
                    index < cells.length - 1;
                    index += 2
                ) {
                    addPair(
                        cells[index].innerText,
                        cells[index + 1].innerText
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
                    addPair(
                        dt.innerText,
                        dd.innerText
                    );
                }
            });

        document
            .querySelectorAll(
                "label, strong, b"
            )
            .forEach(label => {
                const next =
                    label.nextElementSibling;

                if (!next) {
                    return;
                }

                addPair(
                    label.innerText,
                    next.innerText
                );
            });

        document
            .querySelectorAll(
                ".row, .form-group, "
                + ".detail-row, "
                + ".ilan-detay-item"
            )
            .forEach(container => {
                const children =
                    Array.from(
                        container.children
                    );

                if (
                    children.length === 2
                ) {
                    addPair(
                        children[0].innerText,
                        children[1].innerText
                    );
                }
            });

        return results;
    }
    """

    try:
        bulunan_ciftler = sayfa.evaluate(
            script
        )

    except Exception:
        bulunan_ciftler = []

    for kayit in bulunan_ciftler:
        etiket = temizle(
            kayit.get("label")
        ).rstrip(":")

        deger = temizle(
            kayit.get("value")
        )

        if not etiket or not deger:
            continue

        anahtar = anahtar_normalize(
            etiket
        )

        if not anahtar:
            continue

        if anahtar not in alanlar:
            alanlar[anahtar] = {
                "orijinal_etiket": etiket,
                "deger": deger,
            }

    return alanlar


def alan_degeri_bul(
    alanlar,
    olasi_adlar,
):
    """
    Aynı bilgi farklı başlıklarla yazılmışsa
    en yakın eşleşmeyi bulur.
    """

    normalize_adlar = [
        anahtar_normalize(ad)
        for ad in olasi_adlar
    ]

    for olasi_ad in normalize_adlar:
        if olasi_ad in alanlar:
            return alanlar[
                olasi_ad
            ]["deger"]

    for alan_adi, bilgi in alanlar.items():
        for olasi_ad in normalize_adlar:
            if (
                olasi_ad in alan_adi
                or alan_adi in olasi_ad
            ):
                return bilgi["deger"]

    return None


def sayfa_basligini_bul(sayfa):
    """
    Detay sayfasındaki en anlamlı başlığı bulur.
    """

    seciciler = [
        "h1",
        "h2",
        "h3",
        ".ilan-title",
        ".detail-title",
        ".page-title",
        ".card-title",
    ]

    yasak_metinler = [
        "ilan.gov.tr",
        "ilan detay",
        "icra ilanları",
        "tüm ilanlar",
    ]

    for secici in seciciler:
        elemanlar = sayfa.locator(
            f"{secici}:visible"
        )

        for sira in range(
            elemanlar.count()
        ):
            eleman = elemanlar.nth(sira)

            try:
                metin = temizle(
                    eleman.inner_text(
                        timeout=2000
                    )
                )

            except Exception:
                continue

            if len(metin) < 10:
                continue

            metin_kucuk = metin.casefold()

            if any(
                yasak in metin_kucuk
                for yasak in yasak_metinler
            ):
                continue

            return metin

    return None


def detay_bilgilerini_oku(
    sayfa,
    liste_kaydi,
):
    """
    İlan detay sayfasındaki bütün gerekli bilgileri okur.
    """

    alanlar = alan_ciftlerini_oku(
        sayfa
    )

    try:
        tam_metin = temizle(
            sayfa.locator(
                "body"
            ).inner_text(
                timeout=10000
            )
        )

    except Exception:
        tam_metin = ""

    liste_yakin_metni = temizle(
        liste_kaydi.get(
            "yakin_metin"
        )
    )

    birlesik_metin = temizle(
        f"{tam_metin} "
        f"{liste_yakin_metni}"
    )

    baslik = sayfa_basligini_bul(
        sayfa
    )

    if not baslik:
        baslik = temizle(
            liste_kaydi.get(
                "baslik"
            )
        )

    if not baslik:
        baslik = (
            "ilan.gov.tr otomobil ilanı "
            f"#{liste_kaydi.get('ilan_numarasi')}"
        )

    kurum_ham = alan_degeri_bul(
        alanlar,
        [
            "İlanı Veren Kurum",
            "İlanı Veren Birim",
            "Kurum",
            "İcra Dairesi",
            "İcra Müdürlüğü",
            "Satış Memurluğu",
        ],
    )

    kurum = icra_birimini_ayikla(
        kurum_ham
    )

    if not kurum:
        kurum = icra_birimini_ayikla(
            birlesik_metin
        )

    if not kurum:
        kurum = "İcra/Satış Birimi"

    ilan_numarasi = alan_degeri_bul(
        alanlar,
        [
            "İlan Numarası",
            "İlan No",
        ],
    )

    if not ilan_numarasi:
        ilan_numarasi = str(
            liste_kaydi.get(
                "ilan_numarasi",
                "",
            )
        )

    dosya_numarasi = alan_degeri_bul(
        alanlar,
        [
            "Dosya Numarası",
            "Dosya No",
            "Satış Dosya Numarası",
            "Esas Numarası",
        ],
    )

    muhammen_bedel_metni = alan_degeri_bul(
        alanlar,
        [
            "Muhammen Bedel",
            "Muhammen Bedeli",
            "Muhammen Kıymet",
            "Muhammen Kıymeti",
            "Satışa Esas Bedel",
            "Satışa Esas Bedeli",
            "Takdir Edilen Kıymet",
            "Takdir Edilen Değer",
            "Aracın Kıymeti",
            "Taşınırın Kıymeti",
        ],
    )

    # "Adedi" gibi yanlış eşleşmeleri kabul etme.
    if muhammen_bedel_metni:
        para_eslesmesi = re.search(
            r"("
            r"(?:\d{1,3}(?:[.\s]\d{3})+|\d{4,})"
            r"(?:,\d{1,2})?"
            r"(?:\s*(?:TL|₺))?"
            r")",
            str(muhammen_bedel_metni),
            flags=re.IGNORECASE,
        )

        if para_eslesmesi:
            muhammen_bedel_metni = temizle(
                para_eslesmesi.group(1)
            )

            if not re.search(
                r"(?:TL|₺)$",
                muhammen_bedel_metni,
                flags=re.IGNORECASE,
            ):
                muhammen_bedel_metni = (
                    f"{muhammen_bedel_metni} TL"
                )
        else:
            muhammen_bedel_metni = None

    # Yapılandırılmış alanda bulunamadıysa sayfa ve ilan kartı
    # metninin tamamında ara.
    if not muhammen_bedel_metni:
        muhammen_bedel_metni = para_metni_bul(
            birlesik_metin
        )
    ilk_satis_tarihi_metni = alan_degeri_bul(
        alanlar,
        [
            "İlk Satış Tarihi",
            "Birinci Satış Tarihi",
            "1. Satış Tarihi",
            "Birinci İhale Tarihi",
            "1. İhale Tarihi",
            "Birinci Artırma Tarihi",
            "1. Artırma Tarihi",
        ],
    )

    ikinci_satis_tarihi_metni = alan_degeri_bul(
        alanlar,
        [
            "İkinci Satış Tarihi",
            "2. Satış Tarihi",
            "İkinci İhale Tarihi",
            "2. İhale Tarihi",
            "İkinci Artırma Tarihi",
            "2. Artırma Tarihi",
        ],
    )

    metinden_tarihler = (
        satis_tarihlerini_bul(
            birlesik_metin
        )
    )

    # Yapılandırılmış alanda yalnızca tarih varsa,
    # metinden bulunan saatli değeri tercih et.
    ilk_degerde_saat_var = bool(
        ilk_satis_tarihi_metni
        and re.search(
            r"\d{1,2}[:.]\d{2}",
            str(ilk_satis_tarihi_metni),
        )
    )

    ikinci_degerde_saat_var = bool(
        ikinci_satis_tarihi_metni
        and re.search(
            r"\d{1,2}[:.]\d{2}",
            str(ikinci_satis_tarihi_metni),
        )
    )

    if (
        not ilk_degerde_saat_var
        and metinden_tarihler["ilk"]
    ):
        ilk_satis_tarihi_metni = (
            metinden_tarihler["ilk"]
        )

    if (
        not ikinci_degerde_saat_var
        and metinden_tarihler["ikinci"]
    ):
        ikinci_satis_tarihi_metni = (
            metinden_tarihler["ikinci"]
        )
    if not ilk_satis_tarihi_metni:
        ilk_satis_tarihi_metni = (
            metinden_tarihler["ilk"]
        )

    if not ikinci_satis_tarihi_metni:
        ikinci_satis_tarihi_metni = (
            metinden_tarihler["ikinci"]
        )

    ilan_tarihi_metni = alan_degeri_bul(
        alanlar,
        [
            "İlan Tarihi",
            "Yayın Tarihi",
        ],
    )

    sehir = alan_degeri_bul(
        alanlar,
        [
            "İl",
            "Şehir",
            "İlan Yeri",
        ],
    )

    if not sehir:
        sehir = "Tekirdağ"

    ilce = alan_degeri_bul(
        alanlar,
        [
            "İlçe",
        ],
    )

    marka = alan_degeri_bul(
        alanlar,
        [
            "Marka",
            "Araç Markası",
        ],
    )

    model = alan_degeri_bul(
        alanlar,
        [
            "Model",
            "Araç Modeli",
        ],
    )

    model_yili = alan_degeri_bul(
        alanlar,
        [
            "Model Yılı",
            "Model Yili",
        ],
    )

    plaka = alan_degeri_bul(
        alanlar,
        [
            "Plaka",
            "Plaka Numarası",
        ],
    )

    return {
        "kaynak": "ilan.gov.tr",
        "kaynak_kodu": "ILAN_GOV",
        "ilan_numarasi": ilan_numarasi,
        "baslik": baslik,
        "kurum": kurum,
        "dosya_numarasi": dosya_numarasi,
        "sehir": sehir,
        "ilce": ilce,
        "kategori": "arac",
        "kategori_adi": "Araç",
        "alt_kategori": "Otomobil",
        "ikon": "🚗",
        "marka": marka,
        "model": model,
        "model_yili": model_yili,
        "plaka": plaka,
        "muhammen_bedel_metni": (
            muhammen_bedel_metni
        ),
        "muhammen_bedel": para_ayristir(
            muhammen_bedel_metni
        ),
        "ilk_satis_tarihi_metni": (
            ilk_satis_tarihi_metni
        ),
        "ilk_satis_tarihi": tarih_ayristir(
            ilk_satis_tarihi_metni
        ),
        "ikinci_satis_tarihi_metni": (
            ikinci_satis_tarihi_metni
        ),
        "ikinci_satis_tarihi": (
            tarih_ayristir(
                ikinci_satis_tarihi_metni
            )
        ),
        "ilan_tarihi_metni": (
            ilan_tarihi_metni
        ),
        "ilan_tarihi": tarih_ayristir(
            ilan_tarihi_metni
        ),
        "detay_baglantisi": (
            liste_kaydi.get("adres")
        ),
        "liste_basligi": (
            liste_kaydi.get("baslik")
        ),
        "liste_yakin_metni": (
            liste_yakin_metni
        ),
        "tum_okunan_alanlar": alanlar,
    }


def hata_dosyalarini_kaydet(
    sayfa,
    ilan_numarasi,
):
    """
    Okunamayan ilan için HTML ve ekran görüntüsü kaydeder.
    """

    HATA_KLASORU.mkdir(
        exist_ok=True
    )

    guvenli_numara = re.sub(
        r"[^0-9A-Za-z_-]",
        "_",
        str(ilan_numarasi),
    )

    html_dosyasi = (
        HATA_KLASORU
        / f"{guvenli_numara}.html"
    )

    ekran_dosyasi = (
        HATA_KLASORU
        / f"{guvenli_numara}.png"
    )

    try:
        html_dosyasi.write_text(
            sayfa.content(),
            encoding="utf-8",
        )

    except Exception:
        pass

    try:
        sayfa.screenshot(
            path=str(ekran_dosyasi),
            full_page=True,
        )

    except Exception:
        pass


def main():
    CIKTI_KLASORU.mkdir(
        exist_ok=True
    )

    ilanlar = giris_verisini_oku()

    print("=" * 72)
    print("ilan.gov.tr DETAY OKUMA TESTİ")
    print("=" * 72)
    print(
        "Okunacak Tekirdağ otomobil ilanı: "
        f"{len(ilanlar)}"
    )
    print(
        "Veritabanında değişiklik yapılmayacak."
    )

    detayli_ilanlar = []
    hatalar = []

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
            ignore_https_errors=True,
        )

        sayfa = baglam.new_page()

        try:
            toplam = len(ilanlar)

            for sira, liste_kaydi in enumerate(
                ilanlar,
                start=1,
            ):
                ilan_numarasi = str(
                    liste_kaydi.get(
                        "ilan_numarasi",
                        "",
                    )
                )

                adres = liste_kaydi.get(
                    "adres"
                )

                print()
                print(
                    f"[{sira}/{toplam}] "
                    f"İlan {ilan_numarasi}"
                )
                print(
                    f"Adres: {adres}"
                )

                if not adres:
                    hata_metni = (
                        "Detay bağlantısı bulunamadı."
                    )

                    print(
                        f"HATA: {hata_metni}"
                    )

                    hatalar.append(
                        {
                            "ilan_numarasi": (
                                ilan_numarasi
                            ),
                            "hata": hata_metni,
                        }
                    )

                    continue

                try:
                    cevap = sayfa.goto(
                        adres,
                        wait_until=(
                            "domcontentloaded"
                        ),
                        timeout=60000,
                    )

                    if cevap is not None:
                        print(
                            "HTTP kodu: "
                            f"{cevap.status}"
                        )

                    sayfa.wait_for_timeout(
                        8000
                    )

                    body_metni = temizle(
                        sayfa.locator(
                            "body"
                        ).inner_text(
                            timeout=10000
                        )
                    )

                    engel_ifadeleri = [
                        "captcha",
                        "robot olmadığınızı",
                        "robot olmadiginizi",
                        "access denied",
                        "erişim engellendi",
                        "erisim engellendi",
                    ]

                    bulunan_engel = next(
                        (
                            ifade
                            for ifade
                            in engel_ifadeleri
                            if ifade
                            in body_metni.casefold()
                        ),
                        None,
                    )

                    if bulunan_engel:
                        hata_metni = (
                            "Erişim kontrolü "
                            f"tespit edildi: "
                            f"{bulunan_engel}"
                        )

                        print(
                            f"HATA: {hata_metni}"
                        )

                        hatalar.append(
                            {
                                "ilan_numarasi": (
                                    ilan_numarasi
                                ),
                                "adres": adres,
                                "hata": hata_metni,
                            }
                        )

                        hata_dosyalarini_kaydet(
                            sayfa,
                            ilan_numarasi,
                        )

                        break

                    detay = detay_bilgilerini_oku(
                        sayfa,
                        liste_kaydi,
                    )

                    detayli_ilanlar.append(
                        detay
                    )

                    print(
                        "Başlık: "
                        f"{detay.get('baslik')}"
                    )
                    print(
                        "Kurum: "
                        f"{detay.get('kurum')}"
                    )
                    print(
                        "Bedel: "
                        f"{detay.get('muhammen_bedel_metni')}"
                    )
                    print(
                        "İlk satış: "
                        f"{detay.get('ilk_satis_tarihi')}"
                    )
                    print(
                        "İkinci satış: "
                        f"{detay.get('ikinci_satis_tarihi')}"
                    )

                except PlaywrightTimeoutError as hata:
                    hata_metni = (
                        "Sayfa yükleme zaman aşımı: "
                        f"{hata}"
                    )

                    print(
                        f"HATA: {hata_metni}"
                    )

                    hatalar.append(
                        {
                            "ilan_numarasi": (
                                ilan_numarasi
                            ),
                            "adres": adres,
                            "hata": hata_metni,
                        }
                    )

                    hata_dosyalarini_kaydet(
                        sayfa,
                        ilan_numarasi,
                    )

                except Exception as hata:
                    hata_metni = str(hata)

                    print(
                        f"HATA: {hata_metni}"
                    )

                    hatalar.append(
                        {
                            "ilan_numarasi": (
                                ilan_numarasi
                            ),
                            "adres": adres,
                            "hata": hata_metni,
                        }
                    )

                    hata_dosyalarini_kaydet(
                        sayfa,
                        ilan_numarasi,
                    )

        finally:
            tarayici.close()

    sonuc = {
        "tarama_zamani": (
            datetime.now().isoformat()
        ),
        "girdi_ilan_sayisi": len(
            ilanlar
        ),
        "basarili_detay_sayisi": len(
            detayli_ilanlar
        ),
        "hata_sayisi": len(
            hatalar
        ),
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
        f"Girdi ilanı: {len(ilanlar)}"
    )
    print(
        "Başarılı okunan detay: "
        f"{len(detayli_ilanlar)}"
    )
    print(
        f"Hata: {len(hatalar)}"
    )
    print(
        "Sonuç dosyası: "
        f"{CIKTI_DOSYASI}"
    )
    print()
    print(
        "Veritabanında değişiklik yapılmadı."
    )


if __name__ == "__main__":
    main()