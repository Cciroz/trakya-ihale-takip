const guncellemeButonu = document.getElementById("sgk-guncelleme-butonu");
const guncellemeFormu = document.getElementById("sgk-guncelleme-formu");
const durumAlani = document.getElementById("sgk-guncelleme-durumu");
const favoriSayisiAlani = document.getElementById("favori-sayisi");
const GUNCELLEME_ANAHTARI = "tumKaynaklarGuncellemeBekleniyor";
let durumKontrolZamanlayicisi = null;

function metniGoster(metin, tur = "") {
    if (!durumAlani) return;
    durumAlani.textContent = metin;
    durumAlani.className = "guncelleme-durumu";
    if (tur) durumAlani.classList.add(tur);
}

function butonuCalisiyorYap() {
    if (!guncellemeButonu) return;
    guncellemeButonu.disabled = true;
    guncellemeButonu.textContent = "Güncelleme devam ediyor...";
}

function butonuHazirYap() {
    if (!guncellemeButonu) return;
    guncellemeButonu.disabled = false;
    guncellemeButonu.textContent = "Tüm İlanları Güncelle";
}

function raporMetniOlustur(sonuc) {
    if (!sonuc) return "Güncelleme tamamlandı.";
    const veritabani = sonuc.veritabani || {};
    return (
        `Tamamlandı. Yeni: ${veritabani.eklenen ?? 0}, ` +
        `güncellenen: ${veritabani.guncellenen ?? 0}, ` +
        `değişmeyen: ${veritabani.degismeyen ?? 0}, ` +
        `pasif: ${veritabani.pasif_yapilan ?? 0}.`
    );
}

function zamanlayiciyiBaslat() {
    if (durumKontrolZamanlayicisi) return;
    durumKontrolZamanlayicisi = window.setInterval(durumuKontrolEt, 3000);
}

function zamanlayiciyiDurdur() {
    if (!durumKontrolZamanlayicisi) return;
    window.clearInterval(durumKontrolZamanlayicisi);
    durumKontrolZamanlayicisi = null;
}

async function durumuKontrolEt() {
    try {
        const cevap = await fetch("/sgk-guncelleme-durumu", { cache: "no-store" });
        if (!cevap.ok) throw new Error(`HTTP ${cevap.status}`);
        const durum = await cevap.json();

        if (durum.calisiyor) {
            sessionStorage.setItem(GUNCELLEME_ANAHTARI, "1");
            butonuCalisiyorYap();
            metniGoster("Tüm ilan kaynakları sırayla güncelleniyor. Bu işlem birkaç dakika sürebilir.");
            zamanlayiciyiBaslat();
            return;
        }

        butonuHazirYap();

        if (durum.hata) {
            metniGoster(`Güncelleme hatası: ${durum.hata}`, "hatali");
            sessionStorage.removeItem(GUNCELLEME_ANAHTARI);
            zamanlayiciyiDurdur();
            return;
        }

        const bekleniyor = sessionStorage.getItem(GUNCELLEME_ANAHTARI) === "1";
        if (bekleniyor && durum.bitis && durum.sonuc) {
            metniGoster(raporMetniOlustur(durum.sonuc), "basarili");
            sessionStorage.removeItem(GUNCELLEME_ANAHTARI);
            zamanlayiciyiDurdur();
            window.setTimeout(() => window.location.reload(), 1500);
            return;
        }

        zamanlayiciyiDurdur();
    } catch (hata) {
        metniGoster("Güncelleme durumu alınamadı.", "hatali");
        console.error(hata);
    }
}

async function favoriDegistir(buton) {
    const ilanId = buton.dataset.ilanId;
    if (!ilanId || buton.disabled) return;

    buton.disabled = true;

    try {
        const cevap = await fetch(`/api/ilanlar/${ilanId}/favori`, {
            method: "POST",
            headers: { "Accept": "application/json" },
        });

        const sonuc = await cevap.json();
        if (!cevap.ok || !sonuc.basarili) {
            throw new Error(sonuc.hata || `HTTP ${cevap.status}`);
        }

        buton.classList.toggle("favori", sonuc.favori);
        buton.textContent = sonuc.favori ? "★" : "☆";
        const aciklama = sonuc.favori ? "Favorilerden çıkar" : "Favorilere ekle";
        buton.setAttribute("aria-label", aciklama);
        buton.title = aciklama;

        if (favoriSayisiAlani) {
            const mevcut = Number.parseInt(favoriSayisiAlani.textContent, 10) || 0;
            favoriSayisiAlani.textContent = String(
                Math.max(0, mevcut + (sonuc.favori ? 1 : -1))
            );
        }

        const parametreler = new URLSearchParams(window.location.search);
        if (!sonuc.favori && parametreler.get("favoriler") === "1") {
            buton.closest(".ilan-karti")?.remove();
            const kalanKartlar = document.querySelectorAll(".ilan-karti").length;
            if (kalanKartlar === 0) window.location.reload();
        }
    } catch (hata) {
        console.error(hata);
        window.alert("Favori durumu kaydedilemedi. Lütfen tekrar dene.");
    } finally {
        buton.disabled = false;
    }
}

if (guncellemeFormu) {
    guncellemeFormu.addEventListener("submit", () => {
        sessionStorage.setItem(GUNCELLEME_ANAHTARI, "1");
        butonuCalisiyorYap();
        metniGoster("Tüm ilan kaynakları için güncelleme başlatılıyor...");
    });
}

document.querySelectorAll(".favori-butonu").forEach((buton) => {
    buton.addEventListener("click", () => favoriDegistir(buton));
});

durumuKontrolEt();
