"""Web sayfası verisi: günün üst / alt seçimleri ve geçmişte sonuçlarıyla gösterilmesi. Ağa ve veritabanına çıkmaz."""
import unittest

import pandas as pd

import config
import site_veri

ISTATISTIKLER = ("sayi", "ribaund", "asist", "ucluk", "sayi+ribaund+asist")


def satirlar(kimlik, isim, mac_id, tahmin, sezon, gercek, dakika=30.0):
    """Bir oyuncunun tahmin satırları; tahmin / sezon / gercek: istatistik -> değer (gercek None ise oynamadı)."""
    return [{"oyuncu_id": kimlik, "mac_id": mac_id, "istatistik": ist, "tahmin": tahmin[ist], "ust": tahmin[ist] * 1.5, "guven": 90.0,
             "sezon_ort": sezon.get(ist), "gerceklesen": None if gercek is None else gercek[ist], "dakika": dakika,
             "isim": isim, "takim": "AAA", "mac": "BBB @ AAA"} for ist in ISTATISTIKLER]


def ornek():
    sezon = {"sayi": 20.2, "ribaund": 6.4, "asist": 5.3, "ucluk": 2.1}
    yuksek = {"sayi": 27.0, "ribaund": 6.5, "asist": 5.5, "ucluk": 2.5, "sayi+ribaund+asist": 39.0}        # sayıda belirgin üst
    dusuk = {"sayi": 13.0, "ribaund": 6.5, "asist": 5.5, "ucluk": 2.5, "sayi+ribaund+asist": 25.0}         # sayıda belirgin alt
    oynadi = {"sayi": 30, "ribaund": 7, "asist": 5, "ucluk": 3, "sayi+ribaund+asist": 42}
    return pd.DataFrame(satirlar(1, "Oynayan Oyuncu", "M1", yuksek, sezon, oynadi)
                        + satirlar(2, "Oynamayan Oyuncu", "M1", dusuk, sezon, None)
                        + satirlar(3, "Baska Mac", "M2", dusuk, sezon, None))


class UstAltSecimTesti(unittest.TestCase):
    def test_puanli_secimler_gosterilenlerle_ayni(self):
        df = ornek()
        gosterilen = site_veri.ust_alt_secimleri(df)
        sonuclu = site_veri.ust_alt_secimleri(df, puanli=True)
        anahtar = lambda x: (x["oyuncu"], x["ist"], x["cizgi"], x["taraf"], x["olasilik"])
        self.assertEqual([anahtar(x) for x in gosterilen], [anahtar(x) for x in sonuclu])
        self.assertTrue(gosterilen and all("tuttu" not in x for x in gosterilen))

    def test_sonuc_alanlari(self):
        s = {x["oyuncu"]: x for x in site_veri.ust_alt_secimleri(ornek(), puanli=True)}
        self.assertEqual(set(s), {"Oynayan Oyuncu", "Oynamayan Oyuncu", "Baska Mac"})
        oynayan = s["Oynayan Oyuncu"]
        self.assertEqual((oynayan["taraf"], oynayan["tuttu"], oynayan["bitti"]), ("ust", 1, True))
        self.assertGreater(oynayan["gercek"], oynayan["cizgi"])
        # Maçı sonuçlanmış ama oynamamış: sonuç yok, maç bitti. Maçı henüz sonuçlanmamış: sonuç yok, maç bitmedi.
        self.assertEqual([(s[k]["gercek"], s[k]["tuttu"], s[k]["bitti"]) for k in ("Oynamayan Oyuncu", "Baska Mac")],
                         [(None, None, True), (None, None, False)])

    def test_yalniz_oynayanlar(self):
        s = site_veri.ust_alt_secimleri(ornek(), puanli=True, yalniz_oynayanlar=True)
        self.assertEqual({x["oyuncu"] for x in s}, {"Oynayan Oyuncu"})

    def test_cizgi_sezon_ortalamasindan(self):
        s = site_veri.ust_alt_secimleri(ornek())
        self.assertTrue(all(x["cizgi"] == {"sayi": 20.5, "sayi+ribaund+asist": 31.5}.get(x["ist"], x["cizgi"]) for x in s))
        self.assertTrue(all(x["olasilik"] >= 100 * site_veri.UA_MIN_OLASILIK for x in s))


def kolay_barem():
    """Üçlük baremi kendiliğinden kolay (ortalama 2,05, barem 2,5); model yalnızca sayıda sezon ortalamasından ayrılıyor."""
    sezon = {"sayi": 20.2, "ribaund": 6.4, "asist": 5.3, "ucluk": 2.05}
    tahmin = {"sayi": 19.0, "ribaund": 6.4, "asist": 5.3, "ucluk": 2.05, "sayi+ribaund+asist": 30.7}       # sayı alt %62, üçlük alt %66
    return pd.DataFrame(satirlar(1, "Oyuncu", "M1", tahmin, sezon, None))


class SiralamaTesti(unittest.TestCase):
    def test_eski_kural_en_yuksek_olasilik(self):
        s = site_veri.ust_alt_secimleri(kolay_barem(), fark_sirasi=False)
        self.assertEqual([(x["ist"], x["taraf"]) for x in s], [("ucluk", "alt")])
        self.assertEqual(s[0]["fark"], 0)                     # model üçlükte sezon ortalamasına hiçbir şey katmıyor

    def test_fark_sirasi_modelin_ayrildigi_istatistigi_secer(self):
        s = site_veri.ust_alt_secimleri(kolay_barem())
        self.assertEqual([(x["ist"], x["taraf"]) for x in s], [("sayi", "alt")])
        self.assertGreater(s[0]["fark"], 0)
        self.assertGreaterEqual(s[0]["olasilik"], 100 * site_veri.UA_MIN_OLASILIK)

    def test_farki_olmayan_aday_alinmaz(self):
        df = kolay_barem()
        df.loc[df["istatistik"].isin(["sayi", "sayi+ribaund+asist"]), "tahmin"] = [20.2, 31.9]      # model hiçbir istatistikte ayrılmıyor
        df["ust"] = df["tahmin"] * 1.5
        self.assertEqual(site_veri.ust_alt_secimleri(df), [])
        self.assertEqual(len(site_veri.ust_alt_secimleri(df, fark_sirasi=False)), 1)

    def test_baslangic_tarihi(self):
        once = "2026-11-24"
        self.assertLess(once, site_veri.UA_FARK_BASLANGIC)
        self.assertFalse(site_veri.fark_sirasi_mi(once, "canli"))                    # yayımlandığı kuralla kalır
        self.assertTrue(site_veri.fark_sirasi_mi(site_veri.UA_FARK_BASLANGIC, "canli"))
        self.assertTrue(site_veri.fark_sirasi_mi(once, "geri_test"))

    def test_barem_olasiligi_tahminden_bagimsiz(self):
        # Tahmin sezon ortalamasına eşitse baremin verdiği olasılık modelin olasılığıdır.
        self.assertAlmostEqual(site_veri.barem_olasiligi(2.05, 2.05, 0.8, 2.5), site_veri.ust_alt.ust_olasiligi(2.05, 0.8, 2.5))
        self.assertLess(site_veri.barem_olasiligi(2.05, 2.05, 0.8, 2.5), 0.42)       # yani alt en az %58: barem kendiliğinden kolay


def barem(cizgi, ust=1.91, alt=1.91):
    return {"cizgi": cizgi, "ust": ust, "alt": alt, "zaman": "2026-12-03T17:30:00+00:00"}


class GercekBaremTesti(unittest.TestCase):
    """Bahis sitesinin baremi verilince: çizgi oradan gelir, ölçüt oranların söylediği olasılıktır, baremi olmayan aday olmaz."""

    def test_cizgi_ve_oran_siteden_gelir(self):
        # Model sayıda belirgin üst diyor (27,0); site baremi 22,5'e çekmiş. Oynamayan oyuncunun baremi yok.
        baremler = {("M1", 1, "sayi"): barem(22.5, ust=1.80, alt=2.00)}
        s = site_veri.ust_alt_secimleri(ornek(), puanli=True, baremler=baremler)
        self.assertEqual([(x["oyuncu"], x["ist"], x["cizgi"], x["taraf"]) for x in s], [("Oynayan Oyuncu", "sayi", 22.5, "ust")])
        x = s[0]
        self.assertEqual((x["oran"], x["site"]), (1.80, 53))                       # 1/1,80 ÷ (1/1,80 + 1/2,00) = %52,6
        self.assertEqual(x["fark"], x["olasilik"] - 53)
        self.assertEqual((x["gercek"], x["tuttu"]), (30, 1))

    def test_site_ile_ayni_fikirdeyse_secilmez(self):
        # Site baremi modelin tahminine getirmiş ve o tarafı favori yapmış: modelin siteye kattığı fark yok.
        df = ornek()
        self.assertEqual(site_veri.ust_alt_secimleri(df, baremler={("M1", 1, "sayi"): barem(26.5, ust=1.50, alt=2.60)}), [])
        # Aynı barem dengeli oranla verilseydi model %50'den pek ayrılmaz, eşiği geçemezdi.
        self.assertEqual(site_veri.ust_alt_secimleri(df, baremler={("M1", 1, "sayi"): barem(26.5)}), [])

    def test_sira_siteye_gore_farka_gore(self):
        # İki oyuncu da sayıda alt (%aynı olasılık); site birinde altı zaten favori yapmış, ötekinde yapmamış.
        baremler = {("M1", 2, "sayi"): barem(16.5, ust=2.30, alt=1.60), ("M2", 3, "sayi"): barem(16.5, ust=1.80, alt=2.00)}
        s = site_veri.ust_alt_secimleri(ornek(), baremler=baremler)
        self.assertEqual([x["oyuncu"] for x in s], ["Baska Mac", "Oynamayan Oyuncu"])
        self.assertEqual(s[0]["olasilik"], s[1]["olasilik"])
        self.assertGreater(s[0]["fark"], s[1]["fark"])
        self.assertEqual([x["oran"] for x in s], [2.00, 1.60])                     # seçilen (alt) tarafın oranı

    def test_en_kucuk_barem_ve_iade(self):
        df = ornek()
        self.assertEqual(site_veri.ust_alt_secimleri(df, baremler={("M1", 1, "sayi"): barem(7.5)}), [])       # sayıda 8,5'in altındaki barem alınmaz
        x = site_veri.ust_alt_secimleri(df, puanli=True, baremler={("M1", 1, "sayi"): barem(22.5, ust=1.80, alt=2.00), ("M1", 1, "ribaund"): barem(4.5)})
        self.assertEqual([k["taraf"] for k in x], ["ust"])                         # ikisi de üst: taraf başına oyuncudan bir seçim
        iade = site_veri.ust_alt_secimleri(df, puanli=True, baremler={("M1", 1, "sayi"): barem(30.0, ust=2.40, alt=1.55)})
        self.assertEqual([(k["taraf"], k["gercek"], k["tuttu"], k.get("itme")) for k in iade], [("alt", 30, None, True)])   # 30 sayı, barem 30: sayılmaz

    def test_ucluk_secimlere_alinmaz(self):
        gun, once = site_veri.UA_UCLUKSUZ_BASLANGIC, "2026-12-06"
        self.assertLess(once, gun)
        self.assertIn("ucluk", site_veri.secim_istatistikleri(once, "canli"))                 # önceki gün yayımlandığı kuralla kalır
        self.assertIn("ucluk", site_veri.secim_istatistikleri(gun, "geri_test"))              # geriye dönük günler de
        yeni = site_veri.secim_istatistikleri(gun, "canli")
        self.assertEqual(set(yeni), set(site_veri.UA_ISTATISTIKLERI) - {"ucluk"})
        # Model üçlükte belirgin üst diyor (2,5'e karşı barem 1,5) ve sitede dengeli oran var: eski kuralda seçilir, yenisinde aday değildir.
        baremler = {("M1", 1, "ucluk"): barem(1.5), ("M1", 1, "sayi"): barem(22.5, ust=1.80, alt=2.00)}
        eski = site_veri.ust_alt_secimleri(ornek(), baremler={("M1", 1, "ucluk"): barem(1.5)})
        self.assertEqual([(x["ist"], x["taraf"]) for x in eski], [("ucluk", "ust")])
        self.assertEqual(site_veri.ust_alt_secimleri(ornek(), baremler={("M1", 1, "ucluk"): barem(1.5)}, istatistikler=yeni), [])
        self.assertEqual([x["ist"] for x in site_veri.ust_alt_secimleri(ornek(), baremler=baremler, istatistikler=yeni)], ["sayi"])
        # Barem henüz yokken (sabah) de üçlük aday olmaz.
        self.assertEqual([x["ist"] for x in site_veri.ust_alt_secimleri(kolay_barem(), fark_sirasi=False)], ["ucluk"])
        self.assertNotIn("ucluk", [x["ist"] for x in site_veri.ust_alt_secimleri(kolay_barem(), fark_sirasi=False, istatistikler=yeni)])

    def test_harmanli_yuzde(self):
        gun, once = site_veri.UA_HARMAN_BASLANGIC, "2026-12-20"
        self.assertLess(once, gun)
        self.assertIsNone(site_veri.harman_agirligi(once, "canli"))                           # önceki gün yayımlandığı yüzdeyle kalır
        self.assertIsNone(site_veri.harman_agirligi(gun, "geri_test"))
        w = site_veri.harman_agirligi(gun, "canli")
        self.assertEqual(w, site_veri.UA_HARMAN_AGIRLIK)
        # Bir üst, bir alt seçim: yüzde sitenin olasılığı ile modelinki arasında, siteye w oranında uzak. Seçimler aynı kalır.
        baremler = {("M1", 1, "sayi"): barem(22.5, ust=1.80, alt=2.00), ("M2", 3, "sayi"): barem(16.5, ust=1.80, alt=2.00)}
        ham = site_veri.ust_alt_secimleri(ornek(), baremler=baremler)
        yeni = site_veri.ust_alt_secimleri(ornek(), baremler=baremler, harman=w)
        self.assertEqual({x["taraf"] for x in yeni}, {"ust", "alt"})
        self.assertEqual([{k: v for k, v in x.items() if k != "yuzde"} for x in yeni], ham)
        self.assertTrue(all("yuzde" not in x for x in ham))
        for x in yeni:
            self.assertAlmostEqual(x["yuzde"], x["site"] + w * (x["olasilik"] - x["site"]), delta=1.01)      # alanlar yuvarlanmış
            self.assertTrue(x["site"] <= x["yuzde"] < x["olasilik"])
        # Barem henüz yokken (sabah) harman yapılmaz.
        self.assertTrue(all("yuzde" not in x for x in site_veri.ust_alt_secimleri(ornek(), harman=w)))

    def test_hangi_gunlerde_gercek_barem(self):
        import veritabani
        c = veritabani.baglan(":memory:")
        veritabani.sema_kur(c)
        veritabani.yaz(c, "takimlar", [{"takim_id": t, "kisaltma": f"T{t}", "isim": f"Takım {t}"} for t in (1, 2)])
        veritabani.yaz(c, "oyuncular", [{"oyuncu_id": 10, "isim": "Oyuncu", "takim_id": 1, "pozisyon": "PG"}])
        gun, once = site_veri.UA_BAREM_BASLANGIC, "2026-12-02"
        veritabani.yaz(c, "maclar", [{"mac_id": mac, "tarih": tarih, "ev_takim_id": 1, "dep_takim_id": 2, "durum": "oynanacak"} for mac, tarih in (("a", once), ("b", gun))])
        for mac, tarih in (("a", once), ("b", gun)):
            c.execute("""INSERT INTO oyuncu_barem (mac_id, espn_oyuncu_id, istatistik, oyuncu_id, tarih, cizgi, oran_1, oran_2, saglayici, cekim_zamani)
                         VALUES (?, 99, 'sayi', 10, ?, 18.5, 1.87, 1.95, 'DraftKings', '2026-12-03T17:30:00+00:00')""", (mac, tarih))
        self.assertEqual(site_veri.site_baremleri(c, once), {})                    # başlangıçtan önceki gün yayımlandığı kuralla kalır
        self.assertEqual(site_veri.site_baremleri(c, gun, "geri_test"), {})        # geriye dönük günde site baremi kullanılmaz
        self.assertEqual(site_veri.site_baremleri(c, "2026-12-04"), {})            # baremi henüz çekilmemiş gün: sezon ortalamasından barem
        self.assertEqual(site_veri.site_baremleri(c, gun), {("b", 10, "sayi"): {"cizgi": 18.5, "ust": 1.87, "alt": 1.95, "zaman": "2026-12-03T17:30:00+00:00"}})
        c.close()


if __name__ == "__main__":
    unittest.main()
