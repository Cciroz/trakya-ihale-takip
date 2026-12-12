"""
Veritabanındaki aktif ilanları statik site için JSON'a aktarır.

GitHub Actions her gece güncellemeden sonra bunu çalıştırır:
    python export_json.py

Çıktı: site/data/ilanlar.json
"""

import json
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "ilanlar.db"
UPDATE_REPORT = BASE_DIR / "test_outputs" / "tum_kaynaklar_son_guncelleme.json"
CIKTI = BASE_DIR / "site" / "data" / "ilanlar.json"

ALANLAR = [
    "id",
    "baslik",
    "sehir",
    "ilce",
    "kategori",
    "kategori_adi",
    "ikon",
    "bedel",
    "ihale_tarihi",
    "ikinci_ihale_tarihi",
    "ihale_asamasi",
    "satis_tipi",
    "kurum",
    "kaynak",
    "kaynak_kodu",
    "ilan_numarasi",
    "baglanti",
    "yeni",
    "ilk_gorulme_tarihi",
]


def tarih_iso(deger):
    """SQLite'taki tarih metnini ISO biçimine çevirir (saat dilimi: İstanbul)."""
    if not deger:
        return None
    try:
        return datetime.fromisoformat(str(deger)).isoformat(timespec="minutes")
    except ValueError:
        return None


def tutar(deger):
    if deger is None or deger == "":
        return None
    try:
        return float(Decimal(str(deger)))
    except (InvalidOperation, ValueError):
        return None


def ilanlari_oku():
    if not DATABASE_PATH.exists():
        return []

    with sqlite3.connect(DATABASE_PATH) as baglanti:
        baglanti.row_factory = sqlite3.Row
        satirlar = baglanti.execute(
            f"SELECT {', '.join(ALANLAR)} FROM ilanlar WHERE aktif = 1"
        ).fetchall()

    ilanlar = []
    for satir in satirlar:
        ilan = dict(satir)
        ilan["bedel"] = tutar(ilan["bedel"])
        ilan["yeni"] = bool(ilan["yeni"])
        for alan in ("ihale_tarihi", "ikinci_ihale_tarihi", "ilk_gorulme_tarihi"):
            ilan[alan] = tarih_iso(ilan[alan])
        ilanlar.append(ilan)

    return ilanlar


def raporu_oku():
    if not UPDATE_REPORT.exists():
        return None
    try:
        return json.loads(UPDATE_REPORT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def main():
    ilanlar = ilanlari_oku()
    rapor = raporu_oku() or {}

    kaynak_durumlari = [
        {
            "kaynak": sonuc.get("kaynak"),
            "basarili": bool(sonuc.get("basarili")),
            "hata": sonuc.get("hata"),
            "sayilar": sonuc.get("sayilar"),
        }
        for sonuc in rapor.get("kaynak_sonuclari", [])
    ]

    veri = {
        "olusturulma": datetime.now().isoformat(timespec="minutes"),
        "son_guncelleme": rapor.get("bitis_zamani"),
        "kaynak_durumlari": kaynak_durumlari,
        "ilan_sayisi": len(ilanlar),
        "ilanlar": ilanlar,
    }

    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(
        json.dumps(veri, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"{len(ilanlar)} aktif ilan -> {CIKTI}")


if __name__ == "__main__":
    main()
