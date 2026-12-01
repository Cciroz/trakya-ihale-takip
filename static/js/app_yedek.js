const guncellemeButonu = document.getElementById(
    "sgk-guncelleme-butonu"
);

const guncellemeFormu = document.getElementById(
    "sgk-guncelleme-formu"
);

const durumAlani = document.getElementById(
    "sgk-guncelleme-durumu"
);

const GUNCELLEME_ANAHTARI =
    "sgkGuncellemeBekleniyor";

let durumKontrolZamanlayicisi = null;


function metniGoster(metin, tur = "") {
    if (!durumAlani) {
        return;
    }

    durumAlani.textContent = metin;
    durumAlani.className = "guncelleme-durumu";

    if (tur) {
        durumAlani.classList.add(tur);
    }
}


function butonuCalisiyorYap() {
    if (!guncellemeButonu) {
        return;
    }

    guncellemeButonu.disabled = true;
    guncellemeButonu.textContent =
        "Güncelleme devam ediyor...";
}


function butonuHazirYap() {
    if (!guncellemeButonu) {
        return;
    }

    guncellemeButonu.disabled = false;
    guncellemeButonu.textContent =
        "Tüm İlanları Güncelle";
}


function raporMetniOlustur(sonuc) {
    if (!sonuc) {
        return "Güncelleme tamamlandı.";
    }

    const veritabani = sonuc.veritabani || {};

    const eklenen = veritabani.eklenen ?? 0;
    const guncellenen =
        veritabani.guncellenen ?? 0;
    const degismeyen =
        veritabani.degismeyen ?? 0;
    const pasif =
        veritabani.pasif_yapilan ?? 0;

    return (
        `Tamamlandı. Yeni: ${eklenen}, ` +
        `güncellenen: ${guncellenen}, ` +
        `değişmeyen: ${degismeyen}, ` +
        `pasif: ${pasif}.`
    );
}


function zamanlayiciyiBaslat() {
    if (durumKontrolZamanlayicisi) {
        return;
    }

    durumKontrolZamanlayicisi =
        window.setInterval(
            durumuKontrolEt,
            3000
        );
}


function zamanlayiciyiDurdur() {
    if (!durumKontrolZamanlayicisi) {
        return;
    }

    window.clearInterval(
        durumKontrolZamanlayicisi
    );

    durumKontrolZamanlayicisi = null;
}


async function durumuKontrolEt() {
    try {
        const cevap = await fetch(
            "/sgk-guncelleme-durumu",
            {
                cache: "no-store",
            }
        );

        if (!cevap.ok) {
            throw new Error(
                `HTTP ${cevap.status}`
            );
        }

        const durum = await cevap.json();

        if (durum.calisiyor) {
            sessionStorage.setItem(
                GUNCELLEME_ANAHTARI,
                "1"
            );

            butonuCalisiyorYap();

            metniGoster(
                "Tüm ilanlar arka planda taranıyor. " +
                "Bu işlem birkaç dakika sürebilir."
            );

            zamanlayiciyiBaslat();
            return;
        }

        butonuHazirYap();

        if (durum.hata) {
            metniGoster(
                `Güncelleme hatası: ${durum.hata}`,
                "hatali"
            );

            sessionStorage.removeItem(
                GUNCELLEME_ANAHTARI
            );

            zamanlayiciyiDurdur();
            return;
        }

        const guncellemeBekleniyor =
            sessionStorage.getItem(
                GUNCELLEME_ANAHTARI
            ) === "1";

        if (
            guncellemeBekleniyor &&
            durum.bitis &&
            durum.sonuc
        ) {
            metniGoster(
                raporMetniOlustur(durum.sonuc),
                "basarili"
            );

            sessionStorage.removeItem(
                GUNCELLEME_ANAHTARI
            );

            zamanlayiciyiDurdur();

            window.setTimeout(
                () => {
                    window.location.reload();
                },
                1500
            );

            return;
        }

        zamanlayiciyiDurdur();

    } catch (hata) {
        metniGoster(
            "Güncelleme durumu alınamadı.",
            "hatali"
        );

        console.error(hata);
    }
}


if (guncellemeFormu) {
    guncellemeFormu.addEventListener(
        "submit",
        () => {
            sessionStorage.setItem(
                GUNCELLEME_ANAHTARI,
                "1"
            );

            butonuCalisiyorYap();

            metniGoster(
                "SGK güncellemesi başlatılıyor..."
            );
        }
    );
}


durumuKontrolEt();