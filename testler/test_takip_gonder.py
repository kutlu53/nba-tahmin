"""Takip dosyalarının depoya gönderilmesi (takip_gonder.depoya_gonder). Ağa çıkmaz: uzak depo geçici bir klasördür."""
import logging
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
import takip_gonder


def git(klasor, *arg):
    return subprocess.run(["git", "-C", str(klasor), *arg], capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()


class DepoyaGonderTesti(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.gecici = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        kok = Path(self.gecici.name)
        self.uzak, self.depo, self.klasor = kok / "uzak.git", kok / "depo", kok / "takip_verisi"
        self.klasor.mkdir()
        subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(self.uzak)], check=True, capture_output=True)
        subprocess.run(["git", "clone", "--quiet", str(self.uzak), str(self.depo)], check=True, capture_output=True)
        for anahtar, deger in (("user.name", "deneme"), ("user.email", "deneme@example.invalid"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
            git(self.depo, "config", anahtar, deger)
        (self.depo / "README.md").write_text("deneme\n", encoding="utf-8")
        git(self.depo, "checkout", "--quiet", "-B", "main")
        git(self.depo, "add", "README.md")
        git(self.depo, "commit", "--quiet", "-m", "ilk")
        git(self.depo, "push", "--quiet", "origin", "HEAD:main")

    def tearDown(self):
        logging.disable(logging.NOTSET)
        self.gecici.cleanup()

    def dosya(self, tarih, icerik="{}"):
        (self.klasor / f"{tarih}.json").write_text(icerik + "\n", encoding="utf-8", newline="\n")

    def uzaktaki(self):
        return sorted(git(self.uzak, "ls-tree", "-r", "--name-only", "main").splitlines())

    def test_yeni_dosyalar_gonderilir_yinelenince_bir_sey_gonderilmez(self):
        self.dosya("2026-11-22")
        self.dosya("2026-11-23")
        self.assertEqual(takip_gonder.depoya_gonder(self.depo, self.klasor), ["2026-11-22.json", "2026-11-23.json"])
        self.assertEqual(self.uzaktaki(), ["README.md", "takip_verisi/2026-11-22.json", "takip_verisi/2026-11-23.json"])
        self.assertEqual(git(self.uzak, "log", "-1", "--format=%s", "main"), "Takip verisi: 2026-11-22 .. 2026-11-23 (2 gün)")
        self.assertEqual(takip_gonder.depoya_gonder(self.depo, self.klasor), [])
        self.assertEqual(git(self.uzak, "rev-list", "--count", "main"), "2")

    def test_degisen_dosya_yeniden_gonderilir(self):
        self.dosya("2026-11-22")
        takip_gonder.depoya_gonder(self.depo, self.klasor)
        self.dosya("2026-11-22", '{"tarih": "2026-11-22"}')
        self.assertEqual(takip_gonder.depoya_gonder(self.depo, self.klasor), ["2026-11-22.json"])
        self.assertEqual(git(self.uzak, "log", "-1", "--format=%s", "main"), "Takip verisi: 2026-11-22")
        self.assertEqual(git(self.uzak, "show", "main:takip_verisi/2026-11-22.json"), '{"tarih": "2026-11-22"}')

    def test_depodaki_baska_degisikliklere_dokunulmaz(self):
        (self.depo / "README.md").write_text("yarım kalmış bir düzenleme\n", encoding="utf-8")
        (self.depo / "yeni.py").write_text("x = 1\n", encoding="utf-8")
        self.dosya("2026-11-22")
        takip_gonder.depoya_gonder(self.depo, self.klasor)
        self.assertEqual(self.uzaktaki(), ["README.md", "takip_verisi/2026-11-22.json"])
        self.assertEqual(git(self.uzak, "show", "main:README.md"), "deneme")
        self.assertEqual((self.depo / "README.md").read_text(encoding="utf-8"), "yarım kalmış bir düzenleme\n")     # yerelde duruyor

    def test_uzaktaki_yeni_islemeler_once_alinir(self):
        baska = Path(self.gecici.name) / "baska"
        subprocess.run(["git", "clone", "--quiet", str(self.uzak), str(baska)], check=True, capture_output=True)
        for anahtar, deger in (("user.name", "deneme"), ("user.email", "deneme@example.invalid"), ("commit.gpgsign", "false")):
            git(baska, "config", anahtar, deger)
        (baska / "kod.py").write_text("y = 2\n", encoding="utf-8")
        git(baska, "add", "kod.py")
        git(baska, "commit", "--quiet", "-m", "başka yerden")
        git(baska, "push", "--quiet", "origin", "HEAD:main")
        self.dosya("2026-11-22")
        takip_gonder.depoya_gonder(self.depo, self.klasor)
        self.assertEqual(self.uzaktaki(), ["README.md", "kod.py", "takip_verisi/2026-11-22.json"])

    def test_depo_kopyasi_yoksa_hata(self):
        with self.assertRaises(RuntimeError):
            takip_gonder.depoya_gonder(Path(self.gecici.name) / "olmayan", self.klasor)

    def test_gonderilememis_isleme_sonraki_calistirmada_gonderilir(self):
        self.dosya("2026-11-22")
        (self.depo / "takip_verisi").mkdir()
        (self.depo / "takip_verisi" / "2026-11-22.json").write_text("{}\n", encoding="utf-8", newline="\n")
        git(self.depo, "add", "--", "takip_verisi")
        git(self.depo, "commit", "--quiet", "-m", "Takip verisi: 2026-11-22")          # işlendi ama gönderilemedi (ağ kesildi)
        self.assertTrue(takip_gonder.bekleyen_isleme_var(self.depo))
        self.assertEqual(takip_gonder.depoya_gonder(self.depo, self.klasor), [])       # yeni dosya yok ...
        self.assertEqual(self.uzaktaki(), ["README.md", "takip_verisi/2026-11-22.json"])   # ... ama bekleyen işleme gönderildi
        self.assertFalse(takip_gonder.bekleyen_isleme_var(self.depo))


class BekleyenIsTesti(unittest.TestCase):
    """Yapılacak iş olup olmadığı veritabanından ve depo kopyasından, ağa çıkmadan anlaşılır."""

    def setUp(self):
        import veritabani
        self.gecici = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.depo = Path(self.gecici.name)
        (self.depo / "takip_verisi").mkdir()
        self.c = veritabani.baglan(":memory:")
        veritabani.sema_kur(self.c)
        veritabani.yaz(self.c, "takimlar", [{"takim_id": t, "kisaltma": f"T{t}", "isim": f"Takım {t}"} for t in (1, 2)])
        veritabani.yaz(self.c, "oyuncular", [{"oyuncu_id": 10, "isim": "Oyuncu", "takim_id": 1, "pozisyon": "PG"}])
        veritabani.yaz(self.c, "maclar", [
            {"mac_id": "a", "tarih": "2026-11-22", "ev_takim_id": 1, "dep_takim_id": 2, "durum": "oynandi"},
            {"mac_id": "b", "tarih": "2026-11-23", "ev_takim_id": 1, "dep_takim_id": 2, "durum": "oynandi"},
            {"mac_id": "c", "tarih": "2026-11-24", "ev_takim_id": 1, "dep_takim_id": 2, "durum": "oynanacak"}])
        veritabani.yaz(self.c, "oyuncu_mac", [{"oyuncu_id": 10, "mac_id": mac, "takim_id": 1, "rakip_id": 2, "ev_mi": 1, "ilk_bes": 1, "dakika": 30.0,
                                                "sayi": 10, "ribaund": 0, "asist": 0, "ucluk": 0, "top_calma": 0, "blok": 0, "top_kaybi": 0} for mac in ("a", "b")])
        veritabani.yaz(self.c, "takip_mac", [{"oyuncu_id": 10, "mac_id": "a", "olasi_asist": 5, "pas": 40, "ribaund_firsati": 8, "top_dokunusu": 60}])

    def tearDown(self):
        self.c.close()
        self.gecici.cleanup()

    def test_eksik_ve_gonderilmemis_gunler(self):
        import veritabani
        self.assertEqual(takip_gonder.eksik_gunler(self.c), ["2026-11-23"])                   # oynandı, takip verisi yok
        self.assertEqual(takip_gonder.gonderilmemis_gunler(self.c, self.depo), ["2026-11-22"])  # verisi var, dosyası depoda yok
        (self.depo / "takip_verisi" / "2026-11-22.json").write_text("{}\n", encoding="utf-8")
        self.assertEqual(takip_gonder.gonderilmemis_gunler(self.c, self.depo), [])
        veritabani.yaz(self.c, "takip_mac", [{"oyuncu_id": 10, "mac_id": "b", "olasi_asist": 3, "pas": 30, "ribaund_firsati": 6, "top_dokunusu": 50}])
        self.assertEqual(takip_gonder.eksik_gunler(self.c), [])
        self.assertEqual(takip_gonder.gonderilmemis_gunler(self.c, self.depo), ["2026-11-23"])

    def yarim_gun_kur(self):
        """23 Kasım'a ikinci bir maç ekler; günün yalnızca ilk maçında (b) takip verisi vardır."""
        import veritabani
        veritabani.yaz(self.c, "oyuncular", [{"oyuncu_id": 20, "isim": "Öbür oyuncu", "takim_id": 2, "pozisyon": "C"}])
        veritabani.yaz(self.c, "maclar", [{"mac_id": "b2", "tarih": "2026-11-23", "ev_takim_id": 2, "dep_takim_id": 1, "durum": "oynandi"}])
        veritabani.yaz(self.c, "oyuncu_mac", [{"oyuncu_id": 20, "mac_id": "b2", "takim_id": 2, "rakip_id": 1, "ev_mi": 1, "ilk_bes": 1, "dakika": 28.0,
                                                "sayi": 8, "ribaund": 9, "asist": 1, "ucluk": 0, "top_calma": 0, "blok": 1, "top_kaybi": 2}])
        veritabani.yaz(self.c, "takip_mac", [{"oyuncu_id": 10, "mac_id": "b", "olasi_asist": 3, "pas": 30, "ribaund_firsati": 6, "top_dokunusu": 50}])

    def test_yarim_kalan_gun_sure_siniri_icinde_eksik_sayilir(self):
        """Kaynak günün maçlarını ayrı ayrı yayımlayabiliyor: bir maçı gelmiş gün, kalan maçlar için yeniden denenir."""
        import yukle
        self.yarim_gun_kur()
        self.assertEqual(yukle.takip_eksik_gunler(self.c, bugun="2026-11-24"), ["2026-11-23"])
        self.assertEqual(yukle.takip_eksik_gunler(self.c, bugun="2026-11-30"), ["2026-11-23"])     # sınırın son günü (7 gün)
        self.assertEqual(yukle.takip_eksik_gunler(self.c, bugun="2026-12-01"), [])                 # süre doldu: gün bir daha denenmez
        self.c.execute("DELETE FROM takip_mac WHERE mac_id = 'b'")
        self.assertEqual(yukle.takip_eksik_gunler(self.c, bugun="2027-03-01"), ["2026-11-23"])     # hiç verisi olmayan gün her zaman eksik
        with mock.patch("veritabani.abd_bugun", return_value="2026-11-24"):
            self.assertEqual(takip_gonder.eksik_gunler(self.c), yukle.takip_eksik_gunler(self.c))  # gönderici yükleyicinin listesini kullanır

    def test_yarim_kalan_gun_yeniden_cekilince_tamamlanir(self):
        import yukle
        from kaynak import nba_stats
        self.yarim_gun_kur()
        gun = {10: {"olasi_asist": 3, "pas": 30, "ribaund_firsati": 6, "top_dokunusu": 50}, 20: {"olasi_asist": 1, "pas": 12, "ribaund_firsati": 15, "top_dokunusu": 33}}
        with mock.patch("veritabani.abd_bugun", return_value="2026-11-24"), mock.patch.object(config, "VERI_KAYNAGI", "stats"), \
                mock.patch.object(nba_stats, "takip_gunu", return_value=gun) as cekim:
            ozet = yukle.takip_verisini_yukle(self.c)
            self.assertEqual((ozet["gun"], ozet["alinan"], ozet["alinamayan"]), (1, 1, []))
            cekim.assert_called_once_with("2026-11-23")
            self.assertEqual(self.c.execute("SELECT ribaund_firsati FROM takip_mac WHERE mac_id = 'b2' AND oyuncu_id = 20").fetchone()[0], 15)
            self.assertEqual(yukle.takip_verisini_yukle(self.c)["gun"], 0)                         # gün tamam: bir daha istenmez
            cekim.assert_called_once()

    def test_degisen_dosyalar(self):
        klasor = self.depo / "yerel"
        klasor.mkdir()
        yaz = lambda yol, icerik: yol.write_bytes(icerik)
        yaz(klasor / "2026-11-22.json", b'{"a":1}\n')
        yaz(klasor / "2026-11-23.json", b'{"a":2}\n')
        self.assertEqual(takip_gonder.degisen_dosyalar(self.depo, klasor), ["2026-11-22.json", "2026-11-23.json"])   # depoda yok
        yaz(self.depo / "takip_verisi" / "2026-11-22.json", b'{"a":1}\r\n')                         # yalnızca satır sonu farklı: aynı sayılır
        yaz(self.depo / "takip_verisi" / "2026-11-23.json", b'{"a":1}\n')                           # depodaki eski (yarım) içerik
        self.assertEqual(takip_gonder.degisen_dosyalar(self.depo, klasor), ["2026-11-23.json"])
        yaz(self.depo / "takip_verisi" / "2026-11-23.json", b'{"a":2}\n')
        self.assertEqual(takip_gonder.degisen_dosyalar(self.depo, klasor), [])

    def test_git_deposu_olmayan_klasorde_bekleyen_isleme_yok_sayilir(self):
        self.assertFalse(takip_gonder.bekleyen_isleme_var(self.depo))


class YarimGunAkisiTesti(unittest.TestCase):
    """main(): yarım kalan gün tamamlanınca dosyası yeniden yazılır ve gönderilir; yeni veri gelmezse depoya dokunulmaz."""

    def setUp(self):
        import veritabani
        from kaynak import takip_dosya
        logging.disable(logging.CRITICAL)
        self.gecici = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        kok = Path(self.gecici.name)
        self.depo, self.klasor, self.db = kok / "depo", kok / "takip_verisi", kok / "deneme.db"
        (self.depo / "takip_verisi").mkdir(parents=True)
        asil_baglan = veritabani.baglan
        self.baglan = lambda: asil_baglan(self.db)
        self.yamalar = [mock.patch("veritabani.baglan", side_effect=lambda yol=None: asil_baglan(self.db)), mock.patch("veritabani.abd_bugun", return_value="2026-11-24"),
                        mock.patch("yukle.log_kur"), mock.patch.object(takip_gonder, "DEPO", self.depo), mock.patch.object(config, "TAKIP_KLASORU", self.klasor),
                        mock.patch.object(config, "VERI_KAYNAGI", "stats")]
        for yama in self.yamalar:
            yama.start()
        c = self.baglan()
        veritabani.sema_kur(c)
        veritabani.yaz(c, "takimlar", [{"takim_id": t, "kisaltma": f"T{t}", "isim": f"Takım {t}"} for t in (1, 2)])
        veritabani.yaz(c, "oyuncular", [{"oyuncu_id": k, "isim": f"Oyuncu {k}", "takim_id": 1, "pozisyon": "PG"} for k in (10, 20)])
        veritabani.yaz(c, "maclar", [{"mac_id": mac, "tarih": "2026-11-23", "ev_takim_id": 1, "dep_takim_id": 2, "durum": "oynandi"} for mac in ("b", "b2")])
        veritabani.yaz(c, "oyuncu_mac", [{"oyuncu_id": k, "mac_id": mac, "takim_id": 1, "rakip_id": 2, "ev_mi": 1, "ilk_bes": 1, "dakika": 30.0,
                                           "sayi": 10, "ribaund": 0, "asist": 0, "ucluk": 0, "top_calma": 0, "blok": 0, "top_kaybi": 0} for k, mac in ((10, "b"), (20, "b2"))])
        veritabani.yaz(c, "takip_mac", [{"oyuncu_id": 10, "mac_id": "b", **self.GUN[10]}])
        c.commit()
        c.close()
        takip_dosya.gunu_yaz("2026-11-23", {10: self.GUN[10]})                      # yarım günün dosyası daha önce yazılmış ve gönderilmiş
        (self.depo / "takip_verisi" / "2026-11-23.json").write_bytes((self.klasor / "2026-11-23.json").read_bytes())

    GUN = {10: {"olasi_asist": 3, "pas": 30, "ribaund_firsati": 6, "top_dokunusu": 50}, 20: {"olasi_asist": 1, "pas": 12, "ribaund_firsati": 15, "top_dokunusu": 33}}

    def tearDown(self):
        for yama in self.yamalar:
            yama.stop()
        logging.disable(logging.NOTSET)
        self.gecici.cleanup()

    def test_kalan_mac_gelince_dosya_yenilenir_ve_gonderilir(self):
        from kaynak import nba_stats, takip_dosya
        with mock.patch.object(nba_stats, "takip_gunu", return_value=self.GUN), mock.patch.object(takip_gonder, "depoya_gonder", return_value=["2026-11-23.json"]) as gonder:
            self.assertEqual(takip_gonder.main(), 0)
            gonder.assert_called_once()
        self.assertEqual(takip_dosya.takip_gunu("2026-11-23"), self.GUN)             # dosyada artık iki maçın oyuncuları var
        self.assertEqual(takip_gonder.degisen_dosyalar(), ["2026-11-23.json"])       # depodakinden farklı (gönderim burada sahte)

    def test_kalan_mac_hala_yoksa_depoya_dokunulmaz(self):
        from kaynak import nba_stats
        with mock.patch.object(nba_stats, "takip_gunu", return_value={10: self.GUN[10]}) as cekim, mock.patch.object(takip_gonder, "depoya_gonder") as gonder, \
                mock.patch("takip_aktar.aktar") as aktar:
            self.assertEqual(takip_gonder.main(), 0)
            cekim.assert_called_once_with("2026-11-23")                              # yeniden denendi ...
            aktar.assert_not_called()                                                # ... yeni satır gelmedi
            gonder.assert_not_called()

    def test_gonderilememis_degisiklik_veri_tamamken_de_gonderilir(self):
        """Gün tamamlandı, dosya yenilendi ama gönderim yarıda kaldı (ağ): sonraki çalıştırma eksik gün olmasa da gönderir."""
        import veritabani
        from kaynak import nba_stats, takip_dosya
        c = self.baglan()
        veritabani.yaz(c, "takip_mac", [{"oyuncu_id": 20, "mac_id": "b2", **self.GUN[20]}])
        c.commit()
        c.close()
        takip_dosya.gunu_yaz("2026-11-23", self.GUN)
        with mock.patch.object(nba_stats, "takip_gunu", side_effect=AssertionError("eksik gün yok: kaynağa gidilmemeli")), \
                mock.patch.object(takip_gonder, "depoya_gonder", return_value=["2026-11-23.json"]) as gonder:
            self.assertEqual(takip_gonder.main(), 0)
            gonder.assert_called_once()
        (self.depo / "takip_verisi" / "2026-11-23.json").write_bytes((self.klasor / "2026-11-23.json").read_bytes())
        with mock.patch.object(takip_gonder, "depoya_gonder") as gonder:               # her şey güncel: iş yok
            self.assertEqual(takip_gonder.main(), 0)
            gonder.assert_not_called()


if __name__ == "__main__":
    unittest.main()
