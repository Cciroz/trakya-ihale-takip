import atexit
import json
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, jsonify, redirect, render_template, request, url_for
from sqlalchemy import case, func, or_

from models import Ilan, db


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "ilanlar.db"
UPDATE_SCRIPT = BASE_DIR / "sources" / "all_sources_update.py"
UPDATE_REPORT = BASE_DIR / "test_outputs" / "tum_kaynaklar_son_guncelleme.json"
UPDATE_LOG = BASE_DIR / "test_outputs" / "tum_kaynaklar_update.log"

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{DATABASE_PATH.as_posix()}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

update_lock = threading.Lock()
update_state = {
    "calisiyor": False,
    "baslangic": None,
    "bitis": None,
    "sonuc": None,
    "hata": None,
}

scheduler = BackgroundScheduler(timezone="Europe/Istanbul")

SEHIRLER = [
    "Edirne",
    "Kırklareli",
    "Tekirdağ",
    "Çanakkale",
    "Balıkesir",
]

KATEGORILER = [
    {"kod": "arac", "ad": "Araç", "ikon": "🚗"},
    {"kod": "konut", "ad": "Konut ve İşyeri", "ikon": "🏠"},
    {"kod": "arsa", "ad": "Arsa ve Arazi", "ikon": "🌳"},
]

KAYNAKLAR = ["SGK", "ilan.gov.tr", "GİB", "UYAP"]

SIRALAMALAR = [
    ("varsayilan", "Varsayılan"),
    ("ucuz", "Ucuzdan pahalıya"),
    ("pahali", "Pahalıdan ucuza"),
    ("az", "Alfabetik A-Z"),
    ("za", "Alfabetik Z-A"),
    ("yakin_tarih", "En yakın ihale tarihi"),
]


def update_raporunu_oku():
    if not UPDATE_REPORT.exists():
        return None

    try:
        return json.loads(UPDATE_REPORT.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def update_arka_planda_calistir():
    with update_lock:
        update_state["calisiyor"] = True
        update_state["baslangic"] = datetime.now().isoformat()
        update_state["bitis"] = None
        update_state["sonuc"] = None
        update_state["hata"] = None

    try:
        UPDATE_LOG.parent.mkdir(exist_ok=True)

        with UPDATE_LOG.open("w", encoding="utf-8") as log_dosyasi:
            sonuc = subprocess.run(
                [sys.executable, "-u", str(UPDATE_SCRIPT)],
                cwd=str(BASE_DIR),
                stdout=log_dosyasi,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=10800,
                check=False,
            )

        rapor = update_raporunu_oku()

        with update_lock:
            if sonuc.returncode == 0:
                update_state["sonuc"] = rapor
            else:
                update_state["hata"] = (
                    "Güncelleme işlemi "
                    f"{sonuc.returncode} çıkış koduyla tamamlandı. "
                    "Log dosyasını kontrol et."
                )

    except subprocess.TimeoutExpired:
        with update_lock:
            update_state["hata"] = "Güncelleme 3 saat içinde tamamlanamadı."
    except Exception as hata:
        with update_lock:
            update_state["hata"] = str(hata)
    finally:
        with update_lock:
            update_state["calisiyor"] = False
            update_state["bitis"] = datetime.now().isoformat()


def update_baslat():
    with update_lock:
        if update_state["calisiyor"]:
            return False
        update_state["calisiyor"] = True

    is_parcacigi = threading.Thread(
        target=update_arka_planda_calistir,
        daemon=True,
        name="tum-kaynaklar-guncelleme",
    )
    is_parcacigi.start()
    return True


def veritabanini_hazirla():
    db.create_all()


def ilan_sorgusu_olustur(
    sehir="",
    kategori="",
    kaynak="",
    arama="",
    favoriler=False,
    siralama="varsayilan",
):
    sorgu = db.select(Ilan).where(Ilan.aktif.is_(True))

    if sehir:
        sorgu = sorgu.where(Ilan.sehir == sehir)
    if kategori:
        sorgu = sorgu.where(Ilan.kategori == kategori)
    if kaynak:
        sorgu = sorgu.where(Ilan.kaynak == kaynak)
    if favoriler:
        sorgu = sorgu.where(Ilan.favori.is_(True))
    if arama:
        arama_metni = f"%{arama.strip()}%"
        sorgu = sorgu.where(
            or_(
                Ilan.baslik.ilike(arama_metni),
                Ilan.sehir.ilike(arama_metni),
                Ilan.ilce.ilike(arama_metni),
                Ilan.kurum.ilike(arama_metni),
                Ilan.ilan_numarasi.ilike(arama_metni),
                Ilan.satis_tipi.ilike(arama_metni),
            )
        )

    if siralama == "ucuz":
        sorgu = sorgu.order_by(Ilan.bedel.is_(None), Ilan.bedel.asc(), Ilan.id.desc())
    elif siralama == "pahali":
        sorgu = sorgu.order_by(Ilan.bedel.is_(None), Ilan.bedel.desc(), Ilan.id.desc())
    elif siralama == "az":
        sorgu = sorgu.order_by(func.lower(Ilan.baslik).asc(), Ilan.id.desc())
    elif siralama == "za":
        sorgu = sorgu.order_by(func.lower(Ilan.baslik).desc(), Ilan.id.desc())
    elif siralama == "yakin_tarih":
        simdi = datetime.now()
        yakin_tarih = case(
            (
                (Ilan.ihale_tarihi.is_not(None))
                & (Ilan.ihale_tarihi >= simdi)
                & (
                    Ilan.ikinci_ihale_tarihi.is_(None)
                    | (Ilan.ikinci_ihale_tarihi < simdi)
                    | (Ilan.ihale_tarihi <= Ilan.ikinci_ihale_tarihi)
                ),
                Ilan.ihale_tarihi,
            ),
            (
                (Ilan.ikinci_ihale_tarihi.is_not(None))
                & (Ilan.ikinci_ihale_tarihi >= simdi),
                Ilan.ikinci_ihale_tarihi,
            ),
            else_=None,
        )
        sorgu = sorgu.order_by(yakin_tarih.is_(None), yakin_tarih.asc(), Ilan.id.desc())
    else:
        sorgu = sorgu.order_by(
            Ilan.ihale_tarihi.is_(None),
            Ilan.ihale_tarihi.asc(),
            Ilan.id.desc(),
        )

    return sorgu


@app.post("/sgk-guncelle")
def sgk_guncelle():
    update_baslat()
    return redirect(url_for("ana_sayfa"))


@app.get("/sgk-guncelleme-durumu")
def sgk_guncelleme_durumu():
    with update_lock:
        durum = dict(update_state)

    if not durum["calisiyor"] and durum["sonuc"] is None:
        durum["sonuc"] = update_raporunu_oku()

    return jsonify(durum)


@app.post("/api/ilanlar/<int:ilan_id>/favori")
def ilan_favori_degistir(ilan_id):
    ilan = db.session.get(Ilan, ilan_id)

    if ilan is None:
        return jsonify({"basarili": False, "hata": "İlan bulunamadı."}), 404

    ilan.favori = not bool(ilan.favori)
    db.session.commit()

    return jsonify(
        {
            "basarili": True,
            "ilan_id": ilan.id,
            "favori": ilan.favori,
        }
    )


@app.route("/")
def ana_sayfa():
    secili_sehir = request.args.get("sehir", "").strip()
    secili_kategori = request.args.get("kategori", "").strip()
    secili_kaynak = request.args.get("kaynak", "").strip()
    secili_arama = request.args.get("arama", "").strip()
    secili_siralama = request.args.get("siralama", "varsayilan").strip()
    favoriler = request.args.get("favoriler", "") == "1"

    gecerli_siralamalar = {kod for kod, _ in SIRALAMALAR}
    if secili_siralama not in gecerli_siralamalar:
        secili_siralama = "varsayilan"

    sorgu = ilan_sorgusu_olustur(
        sehir=secili_sehir,
        kategori=secili_kategori,
        kaynak=secili_kaynak,
        arama=secili_arama,
        favoriler=favoriler,
        siralama=secili_siralama,
    )
    ilanlar = db.session.scalars(sorgu).all()

    favori_sayisi = db.session.scalar(
        db.select(func.count(Ilan.id)).where(
            Ilan.aktif.is_(True),
            Ilan.favori.is_(True),
        )
    ) or 0

    rapor = update_raporunu_oku()
    son_guncelleme = "Henüz güncellenmedi"

    if rapor and rapor.get("bitis_zamani"):
        try:
            son_guncelleme = datetime.fromisoformat(
                rapor["bitis_zamani"]
            ).strftime("%d.%m.%Y %H:%M")
        except (ValueError, TypeError):
            son_guncelleme = "Bilinmiyor"

    with update_lock:
        guncelleme_devam_ediyor = update_state["calisiyor"]

    return render_template(
        "index.html",
        ilanlar=ilanlar,
        sehirler=SEHIRLER,
        kategoriler=KATEGORILER,
        kaynaklar=KAYNAKLAR,
        siralamalar=SIRALAMALAR,
        secili_sehir=secili_sehir,
        secili_kategori=secili_kategori,
        secili_kaynak=secili_kaynak,
        secili_arama=secili_arama,
        secili_siralama=secili_siralama,
        favoriler=favoriler,
        favori_sayisi=favori_sayisi,
        son_guncelleme=son_guncelleme,
        sgk_guncelleme_devam_ediyor=guncelleme_devam_ediyor,
    )


def gece_guncellemesini_baslat():
    print("\n" + "=" * 72)
    print("OTOMATİK GECE GÜNCELLEMESİ")
    print(f"Başlangıç: {datetime.now():%d.%m.%Y %H:%M:%S}")
    print("=" * 72)
    update_baslat()


def zamanlayiciyi_baslat():
    if scheduler.running:
        return

    scheduler.add_job(
        func=gece_guncellemesini_baslat,
        trigger="cron",
        hour=0,
        minute=0,
        second=0,
        id="gece-ihale-guncellemesi",
        name="Her gece ihale ilanlarını güncelle",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.start()
    print("Otomatik güncelleme zamanlayıcısı çalışıyor.")
    print("Planlanan saat: Her gece 00:00")
    print("Saat dilimi: Europe/Istanbul")


def zamanlayiciyi_durdur():
    if scheduler.running:
        scheduler.shutdown(wait=False)


atexit.register(zamanlayiciyi_durdur)

with app.app_context():
    veritabanini_hazirla()


if __name__ == "__main__":
    zamanlayiciyi_baslat()
    app.run(debug=True, use_reloader=False)
