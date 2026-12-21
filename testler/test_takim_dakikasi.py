"""Takım dakikasını denkleştirme etkeni: eksik çoksa dakika artar, kadro tamsa azalır, bilgi yoksa etkisizdir."""
import unittest

import config
import etkenler
import tahmin
import veritabani
from etkenler import Mac, Oyuncu, takim_dakikasi

GUN = "2026-11-20"
MAC = Mac("bugun", GUN, 1, 2)
OYUNCU = Oyuncu(10, "Oyuncu 10", 1, "PG")


def kur(oyuncu_sayisi=9, dakika=28.0):
    """Takım 1'in 5 maçı; her maçta `oyuncu_sayisi` oyuncu `dakika` dk oynar (beklenen dakikaları da odur)."""
    c = veritabani.baglan(":memory:")
    veritabani.sema_kur(c)
    veritabani.yaz(c, "takimlar", [{"takim_id": t, "kisaltma": f"T{t}", "isim": f"Takım {t}"} for t in (1, 2)])
    veritabani.yaz(c, "oyuncular", [{"oyuncu_id": 10 + i, "isim": f"Oyuncu {10 + i}", "takim_id": 1, "pozisyon": "PG"} for i in range(oyuncu_sayisi)])
    veritabani.yaz(c, "maclar", [{"mac_id": f"g{i}", "tarih": f"2026-11-0{i}", "ev_takim_id": 1, "dep_takim_id": 2, "durum": "oynandi"} for i in range(1, 6)]
                   + [{"mac_id": "bugun", "tarih": GUN, "ev_takim_id": 1, "dep_takim_id": 2, "durum": "oynanacak"}])
    veritabani.yaz(c, "oyuncu_mac", [{"oyuncu_id": 10 + o, "mac_id": f"g{i}", "takim_id": 1, "rakip_id": 2, "ev_mi": 1, "ilk_bes": 1, "dakika": dakika,
                                      "sayi": 10, "ribaund": 4, "asist": 2, "ucluk": 1, "top_calma": 1, "blok": 0, "top_kaybi": 1}
                                     for i in range(1, 6) for o in range(oyuncu_sayisi)])
    return c


def sakat(c, *oyuncular, durum="Out"):
    veritabani.yaz(c, "sakatliklar", [{"kaynak": "espn", "oyuncu_anahtari": str(o), "cekim_tarihi": GUN, "cekim_zamani": veritabani.simdi_utc(),
                                       "oyuncu_id": o, "isim": f"Oyuncu {o}", "takim_id": 1, "durum": durum} for o in oyuncular])


class TakimDakikasiTesti(unittest.TestCase):
    def sonuc(self, c, oyuncu=OYUNCU):
        s = takim_dakikasi.hesapla(oyuncu, MAC, "sayi", tahmin.Baglam(c, GUN))
        c.close()
        return s

    def test_eksik_varsa_kalanlarin_dakikasi_artar(self):
        c = kur()                                   # 9 × 28 = 252: olağan toplam
        sakat(c, 17, 18)                            # ikisi yok: 7 × 28 = 196
        s = self.sonuc(c)
        self.assertAlmostEqual(s.carpan, (config.TAKIM_DAKIKA_REFERANS / 196) ** config.TAKIM_DAKIKA_GUC)
        self.assertTrue(s.veri_var and s.carpan > 1)
        self.assertEqual(s.orneklem, 7)

    def test_kadro_kalabaliksa_azalir_belirsiz_oyuncu_oynar_sayilir(self):
        c = kur(oyuncu_sayisi=11)                   # 11 × 28 = 308
        sakat(c, 17, durum="Day-To-Day")
        s = self.sonuc(c)
        self.assertAlmostEqual(s.carpan, (config.TAKIM_DAKIKA_REFERANS / 308) ** config.TAKIM_DAKIKA_GUC)
        self.assertLess(s.carpan, 1)

    def test_bilgi_yoksa_etkisiz(self):
        s = self.sonuc(kur())                       # sakatlık verisi yok
        self.assertEqual((s.carpan, s.veri_var), (1.0, False))
        c = kur(oyuncu_sayisi=3)                    # üç oyuncunun kaydı var: rotasyon bilgisi eksik
        sakat(c, 12, durum="Day-To-Day")
        s = self.sonuc(c)
        self.assertEqual((s.carpan, s.veri_var), (1.0, False))

    def test_zincirde_dakikayi_degistirir(self):
        c = kur()
        sakat(c, 17, 18)
        b = tahmin.Baglam(c, GUN)
        z = etkenler.uygula(OYUNCU, MAC, "sayi", b, etkenler.acik_etkenler({"takim_dakikasi": {**config.ETKENLER["takim_dakikasi"], "acik": True}}))
        self.assertAlmostEqual(z.dakika_carpani, (config.TAKIM_DAKIKA_REFERANS / 196) ** config.TAKIM_DAKIKA_GUC)
        c.close()


if __name__ == "__main__":
    unittest.main()
