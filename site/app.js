"use strict";

const SEHIRLER = ["Edirne", "Kırklareli", "Tekirdağ", "Çanakkale", "Balıkesir"];
const KATEGORILER = [
  { kod: "arac", ad: "Araç", ikon: "🚗" },
  { kod: "konut", ad: "Konut ve İşyeri", ikon: "🏠" },
  { kod: "arsa", ad: "Arsa ve Arazi", ikon: "🌳" },
];
const SAYFA_BOYUTU = 60;
const FAVORI_ANAHTARI = "trakya-ihale-favoriler";

const durum = {
  ilanlar: [],
  sehir: "",
  kategori: "",
  kaynak: "",
  arama: "",
  siralama: "yakin",
  sadeceFavori: false,
  sadeceYeni: false,
  gosterilecek: SAYFA_BOYUTU,
};

const $ = (id) => document.getElementById(id);
const trKucuk = (s) => (s || "").toLocaleLowerCase("tr-TR");

/* ---------- Favoriler (tarayıcıda saklanır) ---------- */
let favoriler = new Set();
try {
  favoriler = new Set(JSON.parse(localStorage.getItem(FAVORI_ANAHTARI) || "[]"));
} catch (_) { /* depolama kapalıysa favoriler bu oturumda tutulur */ }

function favorileriKaydet() {
  try { localStorage.setItem(FAVORI_ANAHTARI, JSON.stringify([...favoriler])); } catch (_) {}
}
const favoriKey = (ilan) => `${ilan.kaynak_kodu}:${ilan.ilan_numarasi}`;

/* ---------- Biçimlendirme ---------- */
const paraBicimi = new Intl.NumberFormat("tr-TR", { style: "currency", currency: "TRY", maximumFractionDigits: 0 });

function tarihMetni(d) {
  if (!d) return "—";
  const gun = d.toLocaleDateString("tr-TR", { day: "2-digit", month: "2-digit", year: "numeric" });
  if (d.getHours() === 0 && d.getMinutes() === 0) return gun;
  return `${gun} ${d.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" })}`;
}

function gunFarki(d) {
  const bugun = new Date(); bugun.setHours(0, 0, 0, 0);
  const hedef = new Date(d); hedef.setHours(0, 0, 0, 0);
  return Math.round((hedef - bugun) / 86400000);
}

/* En yakın, henüz geçmemiş ihale tarihi */
function yakinTarih(ilan) {
  const bugun = new Date(); bugun.setHours(0, 0, 0, 0);
  return [ilan._t1, ilan._t2].filter((t) => t && t >= bugun).sort((a, b) => a - b)[0] || null;
}

/* ---------- Veri ---------- */
async function veriyiYukle() {
  iskeletGoster();
  try {
    const yanit = await fetch(`data/ilanlar.json?v=${Date.now()}`, { cache: "no-store" });
    if (!yanit.ok) throw new Error(yanit.status);
    const veri = await yanit.json();

    durum.ilanlar = (veri.ilanlar || []).map((ilan) => {
      const t1 = ilan.ihale_tarihi ? new Date(ilan.ihale_tarihi) : null;
      const t2 = ilan.ikinci_ihale_tarihi ? new Date(ilan.ikinci_ihale_tarihi) : null;
      const ekleme = ilan.ilk_gorulme_tarihi ? new Date(ilan.ilk_gorulme_tarihi) : null;
      const kayit = { ...ilan, _t1: t1, _t2: t2, _ekleme: ekleme };
      kayit._yakin = yakinTarih(kayit);
      kayit._ara = trKucuk([ilan.baslik, ilan.sehir, ilan.ilce, ilan.kurum, ilan.ilan_numarasi, ilan.satis_tipi].join(" "));
      kayit._key = favoriKey(ilan);
      return kayit;
    });

    durumuGoster(veri);
  } catch (hata) {
    $("durum-metin").textContent = "Veri yüklenemedi";
    $("durum-nokta").className = "nokta uyari";
    $("liste").innerHTML = `<div class="bos"><div class="ikon">⚠️</div><h3>İlanlar yüklenemedi</h3><p>Sayfayı yenilemeyi dene. Sorun sürerse ilk güncelleme henüz tamamlanmamış olabilir.</p></div>`;
    return;
  }

  filtreleriCiz();
  ciz();
}

function durumuGoster(veri) {
  const zaman = veri.son_guncelleme ? new Date(veri.son_guncelleme) : (veri.olusturulma ? new Date(veri.olusturulma) : null);
  const kaynaklar = veri.kaynak_durumlari || [];
  const hatali = kaynaklar.filter((k) => !k.basarili);

  $("durum-metin").textContent = zaman ? `Güncellendi: ${tarihMetni(zaman)}` : "Henüz güncellenmedi";
  $("durum-nokta").className = `nokta ${hatali.length ? "uyari" : "iyi"}`;
  if (hatali.length) $("durum").title = `Son güncellemede sorun olan kaynaklar: ${hatali.map((k) => k.kaynak).join(", ")}`;

  $("kaynak-durumlari").textContent = kaynaklar.length
    ? "Son güncelleme: " + kaynaklar.map((k) => `${k.kaynak} ${k.basarili ? "✓" : "✗"}`).join(" · ")
    : "";
}

/* ---------- Filtreleme ---------- */
function filtrele({ haric } = {}) {
  const arama = trKucuk(durum.arama.trim());
  return durum.ilanlar.filter((i) =>
    (haric === "sehir" || !durum.sehir || i.sehir === durum.sehir) &&
    (haric === "kategori" || !durum.kategori || i.kategori === durum.kategori) &&
    (haric === "kaynak" || !durum.kaynak || i.kaynak === durum.kaynak) &&
    (!durum.sadeceFavori || favoriler.has(i._key)) &&
    (!durum.sadeceYeni || i.yeni) &&
    (!arama || arama.split(/\s+/).every((p) => i._ara.includes(p)))
  );
}

function sirala(liste) {
  const nullSon = (a, b, f) => (a == null) - (b == null) || (a != null && b != null ? f(a, b) : 0);
  const fonk = {
    yakin: (a, b) => nullSon(a._yakin, b._yakin, (x, y) => x - y) || nullSon(a._t1, b._t1, (x, y) => y - x),
    yeni: (a, b) => nullSon(a._ekleme, b._ekleme, (x, y) => y - x),
    ucuz: (a, b) => nullSon(a.bedel, b.bedel, (x, y) => x - y),
    pahali: (a, b) => nullSon(a.bedel, b.bedel, (x, y) => y - x),
    az: (a, b) => a.baslik.localeCompare(b.baslik, "tr"),
  }[durum.siralama];
  return [...liste].sort(fonk);
}

/* ---------- Çizim ---------- */
function cipGrubu(kap, secenekler, secili, alan, tumEtiket) {
  kap.innerHTML = "";
  const ekle = (deger, etiket, adet) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "cip" + (secili === deger ? " secili" : "");
    b.innerHTML = `<span></span>${adet != null ? `<span class="adet">${adet}</span>` : ""}`;
    b.firstChild.textContent = etiket;
    b.setAttribute("aria-pressed", secili === deger);
    b.onclick = () => { durum[alan] = durum[alan] === deger ? "" : deger; durum.gosterilecek = SAYFA_BOYUTU; filtreleriCiz(); ciz(); };
    kap.appendChild(b);
  };
  ekle("", tumEtiket);
  secenekler.forEach((s) => ekle(s.deger, s.etiket, s.adet));
}

function sayac(liste, alan) {
  const m = new Map();
  liste.forEach((i) => m.set(i[alan], (m.get(i[alan]) || 0) + 1));
  return m;
}

function filtreleriCiz() {
  const sehirSay = sayac(filtrele({ haric: "sehir" }), "sehir");
  cipGrubu($("sehirler"), SEHIRLER.map((s) => ({ deger: s, etiket: s, adet: sehirSay.get(s) || 0 })), durum.sehir, "sehir", "Tüm şehirler");

  const katSay = sayac(filtrele({ haric: "kategori" }), "kategori");
  cipGrubu($("kategoriler"), KATEGORILER.map((k) => ({ deger: k.kod, etiket: `${k.ikon} ${k.ad}`, adet: katSay.get(k.kod) || 0 })), durum.kategori, "kategori", "Tüm kategoriler");

  const kaynakSay = sayac(filtrele({ haric: "kaynak" }), "kaynak");
  const kaynaklar = [...new Set(durum.ilanlar.map((i) => i.kaynak))].sort((a, b) => a.localeCompare(b, "tr"));
  cipGrubu($("kaynaklar"), kaynaklar.map((k) => ({ deger: k, etiket: k, adet: kaynakSay.get(k) || 0 })), durum.kaynak, "kaynak", "Tüm kaynaklar");
}

function kartOlustur(ilan) {
  const kart = $("kart-sablon").content.firstElementChild.cloneNode(true);
  const q = (s) => kart.querySelector(s);
  const kat = KATEGORILER.find((k) => k.kod === ilan.kategori);

  q(".kategori").textContent = `${ilan.ikon || kat?.ikon || ""} ${ilan.kategori_adi || kat?.ad || ""}`;

  const etiketler = q(".etiketler");
  const etiket = (metin, sinif) => {
    const s = document.createElement("span");
    s.className = `etiket ${sinif}`;
    s.textContent = metin;
    etiketler.appendChild(s);
  };
  etiket(ilan.kaynak, "kaynak");
  if (ilan.yeni) etiket("Yeni", "yeni");
  if (ilan._yakin) {
    const g = gunFarki(ilan._yakin);
    if (g === 0) etiket("Bugün", "bugun");
    else if (g <= 7) etiket(`${g} gün kaldı`, "yakin");
  }

  const fav = q(".favori");
  const favoriyiGuncelle = () => {
    const var_ = favoriler.has(ilan._key);
    fav.textContent = var_ ? "★" : "☆";
    fav.setAttribute("aria-pressed", var_);
    fav.title = var_ ? "Favorilerden çıkar" : "Favorilere ekle";
  };
  favoriyiGuncelle();
  fav.onclick = () => {
    favoriler.has(ilan._key) ? favoriler.delete(ilan._key) : favoriler.add(ilan._key);
    favorileriKaydet();
    favoriyiGuncelle();
    $("sayi-favori").textContent = favoriler.size;
    if (durum.sadeceFavori) ciz();
  };

  q(".baslik").textContent = ilan.baslik;
  q(".konum").textContent = `📍 ${ilan.sehir}${ilan.ilce ? " · " + ilan.ilce : ""}`;
  q(".bedel").textContent = ilan.bedel != null ? paraBicimi.format(ilan.bedel) : "Belirtilmemiş";

  const bugun = new Date(); bugun.setHours(0, 0, 0, 0);
  [[".tarih1", ilan._t1], [".tarih2", ilan._t2]].forEach(([s, t]) => {
    q(s).textContent = tarihMetni(t);
    if (t && t < bugun) q(s).classList.add("gecti");
  });

  q(".detay").textContent = [ilan.satis_tipi, ilan.kurum].filter(Boolean).join(" · ") || "";
  q(".no").textContent = `İlan No: ${ilan.ilan_numarasi}`;
  q(".no").title = ilan.ilan_numarasi;
  const link = q("a");
  if (/^https?:\/\//i.test(ilan.baglanti || "")) link.href = ilan.baglanti;
  else link.remove();
  return kart;
}

function ciz() {
  const sonuc = sirala(filtrele());
  const liste = $("liste");
  liste.innerHTML = "";

  if (!sonuc.length) {
    liste.innerHTML = durum.sadeceFavori && !favoriler.size
      ? `<div class="bos"><div class="ikon">☆</div><h3>Henüz favorin yok</h3><p>Kartlardaki yıldıza basarak favori ekleyebilirsin. Favoriler bu tarayıcıda saklanır.</p></div>`
      : `<div class="bos"><div class="ikon">🔎</div><h3>Bu filtrelere uygun ilan yok</h3><p>Filtreleri değiştirerek tekrar dene.</p></div>`;
  } else {
    const parca = document.createDocumentFragment();
    sonuc.slice(0, durum.gosterilecek).forEach((i) => parca.appendChild(kartOlustur(i)));
    liste.appendChild(parca);
  }

  $("daha-fazla-kap").hidden = sonuc.length <= durum.gosterilecek;
  $("daha-fazla").textContent = `Daha fazla göster (${sonuc.length - durum.gosterilecek} kaldı)`;

  const haftaSonu = new Date(); haftaSonu.setHours(0, 0, 0, 0); haftaSonu.setDate(haftaSonu.getDate() + 7);
  $("sayi-gosterilen").textContent = sonuc.length;
  $("sayi-toplam").textContent = durum.ilanlar.length;
  $("sayi-hafta").textContent = durum.ilanlar.filter((i) => i._yakin && i._yakin <= haftaSonu).length;
  $("sayi-favori").textContent = favoriler.size;

  adresiGuncelle();
}

function iskeletGoster() {
  $("liste").innerHTML = Array.from({ length: 6 }, () => `<div class="iskelet"></div>`).join("");
}

/* ---------- Filtreleri adres çubuğunda tut (paylaşılabilir link) ---------- */
function adresiGuncelle() {
  const p = new URLSearchParams();
  ["sehir", "kategori", "kaynak", "arama"].forEach((k) => durum[k] && p.set(k, durum[k]));
  if (durum.siralama !== "yakin") p.set("siralama", durum.siralama);
  if (durum.sadeceFavori) p.set("favori", "1");
  if (durum.sadeceYeni) p.set("yeni", "1");
  const yeni = p.toString() ? `#${p}` : location.pathname;
  history.replaceState(null, "", yeni);
}

function adrestenOku() {
  const p = new URLSearchParams(location.hash.slice(1));
  ["sehir", "kategori", "kaynak", "arama"].forEach((k) => { if (p.get(k)) durum[k] = p.get(k); });
  if (p.get("siralama")) durum.siralama = p.get("siralama");
  durum.sadeceFavori = p.get("favori") === "1";
  durum.sadeceYeni = p.get("yeni") === "1";
  $("arama").value = durum.arama;
  $("siralama").value = durum.siralama;
  $("sadece-favori").checked = durum.sadeceFavori;
  $("sadece-yeni").checked = durum.sadeceYeni;
}

/* ---------- Olaylar ---------- */
let aramaZamanlayici;
$("arama").addEventListener("input", (e) => {
  clearTimeout(aramaZamanlayici);
  aramaZamanlayici = setTimeout(() => { durum.arama = e.target.value; durum.gosterilecek = SAYFA_BOYUTU; filtreleriCiz(); ciz(); }, 150);
});
$("siralama").addEventListener("change", (e) => { durum.siralama = e.target.value; ciz(); });
$("sadece-favori").addEventListener("change", (e) => { durum.sadeceFavori = e.target.checked; durum.gosterilecek = SAYFA_BOYUTU; filtreleriCiz(); ciz(); });
$("sadece-yeni").addEventListener("change", (e) => { durum.sadeceYeni = e.target.checked; durum.gosterilecek = SAYFA_BOYUTU; filtreleriCiz(); ciz(); });
$("daha-fazla").addEventListener("click", () => { durum.gosterilecek += SAYFA_BOYUTU; ciz(); });
$("temizle").addEventListener("click", () => {
  history.replaceState(null, "", location.pathname);
  Object.assign(durum, { sehir: "", kategori: "", kaynak: "", arama: "", siralama: "yakin", sadeceFavori: false, sadeceYeni: false, gosterilecek: SAYFA_BOYUTU });
  adrestenOku();
  filtreleriCiz();
  ciz();
});

adrestenOku();
veriyiYukle();
