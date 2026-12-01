from datetime import datetime

from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


class Ilan(db.Model):
    __tablename__ = "ilanlar"

    id = db.Column(db.Integer, primary_key=True)
    baslik = db.Column(db.String(300), nullable=False)
    sehir = db.Column(db.String(50), nullable=False, index=True)
    ilce = db.Column(db.String(100), nullable=True)
    kategori = db.Column(db.String(30), nullable=False, index=True)
    kategori_adi = db.Column(db.String(100), nullable=False)
    ikon = db.Column(db.String(10), nullable=False)
    bedel = db.Column(db.Numeric(15, 2), nullable=True)
    ihale_tarihi = db.Column(db.DateTime, nullable=True)
    ikinci_ihale_tarihi = db.Column(db.DateTime, nullable=True)
    ihale_asamasi = db.Column(db.String(50), nullable=True)
    satis_tipi = db.Column(db.String(100), nullable=True)
    kurum = db.Column(db.String(300), nullable=True)
    kaynak = db.Column(db.String(50), nullable=False, index=True)
    kaynak_kodu = db.Column(db.String(30), nullable=False)
    ilan_numarasi = db.Column(db.String(150), nullable=False)
    baglanti = db.Column(db.Text, nullable=False)
    yeni = db.Column(db.Boolean, nullable=False, default=True)
    aktif = db.Column(db.Boolean, nullable=False, default=True)
    favori = db.Column(db.Boolean, nullable=False, default=False, index=True)
    ilk_gorulme_tarihi = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.now,
    )
    son_kontrol_tarihi = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "kaynak_kodu",
            "ilan_numarasi",
            name="uq_kaynak_ilan_numarasi",
        ),
    )

    def bedel_metni(self):
        if self.bedel is None:
            return "Belirtilmemiş"

        formatli_tutar = f"{float(self.bedel):,.2f}"
        formatli_tutar = (
            formatli_tutar
            .replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )
        return f"{formatli_tutar} TL"

    @staticmethod
    def _tarih_metni(tarih):
        if tarih is None:
            return "Belirtilmemiş"

        if tarih.hour == 0 and tarih.minute == 0 and tarih.second == 0:
            return tarih.strftime("%d.%m.%Y")

        return tarih.strftime("%d.%m.%Y %H:%M")

    def ihale_tarihi_metni(self):
        return self._tarih_metni(self.ihale_tarihi)

    def ikinci_ihale_tarihi_metni(self):
        return self._tarih_metni(self.ikinci_ihale_tarihi)
