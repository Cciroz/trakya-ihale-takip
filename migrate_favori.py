import sqlite3
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "ilanlar.db"


def main():
    if not DATABASE_PATH.exists():
        raise SystemExit(f"Veritabanı bulunamadı: {DATABASE_PATH}")

    with sqlite3.connect(DATABASE_PATH) as baglanti:
        sutunlar = {
            satir[1]
            for satir in baglanti.execute("PRAGMA table_info(ilanlar)")
        }

        if "favori" in sutunlar:
            print("favori sütunu zaten mevcut. Değişiklik yapılmadı.")
            return

        baglanti.execute(
            "ALTER TABLE ilanlar "
            "ADD COLUMN favori BOOLEAN NOT NULL DEFAULT 0"
        )
        baglanti.execute(
            "CREATE INDEX IF NOT EXISTS ix_ilanlar_favori "
            "ON ilanlar (favori)"
        )
        baglanti.commit()

    print("favori sütunu başarıyla eklendi.")


if __name__ == "__main__":
    main()
