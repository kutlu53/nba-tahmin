"""Paylaşılan web sayfası (Claude Artifact) için veriyi hazırlar: site_veri/ klasörüne JSON dosyaları yazar.

Sayfanın veritabanına bu dosyaları Claude aktarır (sayfa claude.ai üzerinde durur; bilgisayardaki
betikler oraya doğrudan yazamaz). Dosyalar:
    ozet.json               -> site/ozet           günün tarihi, güncelleme zamanı, modelin ölçüte göre durumu
    gun_YYYY-AA-GG.json     -> gunler/YYYY-AA-GG   günün üst / alt seçimleri ve bütün tahminler (maç maç)
    gecmis_YYYY-AA-GG.json  -> gecmis/YYYY-AA-GG   o günün üst / alt seçimleri, gerçekleşen değerler ve hata özeti
    yazilacaklar.json       aktarılacak belgelerin listesi

"Günün üst / alt seçimleri": bahis sitesinin o günkü baremleri çekilmişse (oyuncu_barem tablosu) modelin, sitenin
oranlarının söylediği olasılıktan en çok ayrıldığı üst ve alt tarafları; baremler henüz yoksa modelin sezon ortalamasından
en çok ayrıldığı taraflar (aşağıdaki UA_ ayarları). Canlı bir günün geçmiş belgesinde, o gün sayfada gösterilen seçimlerin aynısı sonuçlarıyla yer alır (oynamayan oyuncu
"oynamadı" görünür).

Çalıştırma:  .venv\\Scripts\\python.exe site_veri.py
"""
import json
import math
import sys

import pandas as pd

import config
import ust_alt
import veritabani

KLASOR = config.KOK / "site_veri"
OZET_ISTATISTIKLERI = ("sayi", "ribaund", "asist", "ucluk")       # hata özeti verilen istatistikler
GECMIS_GUN = 40

# Günün üst / alt seçimleri. Bahis sitesinin baremi yoksa çizgi olarak oyuncunun sezon maç ortalaması (buçuklu) alınır.
UA_ISTATISTIKLERI = {"sayi": 8.5, "ribaund": 3.5, "asist": 2.5, "ucluk": 1.5, "sayi+ribaund+asist": 15.5}   # istatistik: en küçük çizgi
UA_MIN_DAKIKA, UA_MIN_GUVEN, UA_MIN_OLASILIK, UA_ADET = 20, 60, 0.58, 6          # taraf başına en çok UA_ADET seçim, oyuncu başına bir

# Sıralama: seçimler ham olasılığa göre değil, modelin kattığı farka göre sıralanır (olasılık − baremin kendiliğinden
# verdiği olasılık; bkz. barem_olasiligi). Ham olasılık sıralaması düşük baremli istatistikleri, özellikle üçlük altlarını
# öne çıkarıyordu: ortalaması 2,1 olan oyuncunun 2,5 baremi, model hiçbir şey katmadan alt %65 verir.
# 25 Kasım 2026 denemesi (29 gün, 285 seçim): üçlük payı %39 → %14, sayı %21 → %31; tutma oranı %68,8 → %64,2;
# modelin katkısı (tutan − baremin kendiliğinden verdiği) +10,9 → +12,1 puan. Olasılık eşiği (UA_MIN_OLASILIK) aynı kaldı.
UA_FARK_BASLANGIC = "2026-11-25"     # canlı günlerde bu tarihten başlayarak; önceki canlı günler yayımlandıkları kuralla (en yüksek olasılık) kalır


def fark_sirasi_mi(tarih, tur):
    """O günün seçimleri fark sıralamasıyla mı yapılır? Geriye dönük günlerde her zaman; canlı günlerde başlangıç tarihinden sonra."""
    return tur != "canli" or tarih >= UA_FARK_BASLANGIC


# Gerçek barem: bahis sitesinin o günkü oyuncu baremleri çekilmişse (akşam çalıştırması; yukle.oyuncu_baremlerini_yukle)
# seçimler o baremlerle yapılır ve sıralama ölçütü modelin siteye göre farkıdır: modelin olasılığı − oranların söylediği
# olasılık (site payı ayıklanmış). Baremler çekilene kadar (sabah) ve hiç çekilemeyen günde yukarıdaki kural geçerlidir.
# Neden: site baremi modelin gösterdiği yöne çoktan kaydırmış oluyor; sezon ortalamasından barem ile seçilenler gerçek
# baremle oynandığında başa baş kalıyordu. 3 Aralık 2026 denemesi (7 canlı gün, 25 Kasım – 2 Aralık; aynı veride seçilen
# kural, yön gösterir): eski seçimlerin gerçek baremi olanları gerçek baremle 35/64 (%55); bu kuralla 54/82 (%66),
# ortalama oran 1,89, başa baş için gereken %53. En yüksek olasılık sıralaması 59/83 verdi ama ortalama oran 1,66 ile
# yine düşük oranlı favorilere (üçlük altları) kayıyordu. Besleme hangi oranın üst olduğunu yazmıyor; sıranın üst, alt
# olduğu veriyle doğrulandı (oran_1 belirgin düşükken üst %54, oran_2 belirgin düşükken üst %41 gerçekleşti; 4853 barem).
UA_BAREM_BASLANGIC = "2026-12-03"    # canlı günlerde bu tarihten başlayarak; önceki günler yayımlandıkları kuralla kalır


# Üçlük seçimlere alınmaz (tahmin tablolarında ve Üst / Alt sekmesinde durur). 7 Aralık 2026 ölçümü: model üçlükte bareme
# bilgi katmıyor. Geriye dönük 41 günde bütün üçlük alt adayları (olasılık >= 0,58) 855/1321 (%64,7) tuttu, barem
# kendiliğinden %63,8 veriyordu; barem 1,5'te %61,5'e karşı %65,8. Gerçek bareme karşı (11 canlı gün, 625 aday) üçlük
# altı 146/246 (%59,3; başa baş %61), barem 1,5'te 103/183 (%56,3), siteyle en çok ayrışanlar 34/65 (%52); üçlük üstü
# 21/34 (başa baş %62). Aynı ölçüyle sayı, ribaund ve asist altları başa başın 2–5 puan üstündeydi. Beklenen etki küçük
# (aynı 11 günde seçimler 73/119 → 73/116); amaç modelin bilgi katmadığı yerde seçim göstermemek.
UA_UCLUKSUZ_BASLANGIC = "2026-12-07"  # canlı günlerde bu tarihten başlayarak; önceki günler ve geriye dönük günler yayımlandıkları kuralla kalır


def secim_istatistikleri(tarih, tur):
    """O günün seçimlerine aday olabilen istatistikler: {istatistik: en küçük çizgi}"""
    if tur == "canli" and tarih >= UA_UCLUKSUZ_BASLANGIC:
        return {ist: en_kucuk for ist, en_kucuk in UA_ISTATISTIKLERI.items() if ist != "ucluk"}
    return UA_ISTATISTIKLERI


# Sayfada gösterilen yüzde: gerçek baremli seçimlerde modelin ham olasılığı değil, oranların söylediği olasılıkla harmanı:
# yüzde = site + UA_HARMAN_AGIRLIK × (model − site). Seçim ve sıralama değişmez; onlar yine modelin olasılığıyla yapılır.
# Neden: gerçek baremli ilk 16 canlı günde (3–20 Aralık 2026) model seçimlerine ortalama %66,5 dedi, 91/164 (%55,5) tuttu;
# site %49,6 diyordu. Ağırlık 25 Kasım – 6 Aralık adaylarından öğrenildi (0,32), 7–20 Aralık'ta sınandı: harman %55,1,
# gerçekleşen %53,6, ham model %66,9. Yüzdeyi gerçeğe yaklaştırır, seçimlerin tutma oranını artırmaz.
UA_HARMAN_AGIRLIK = 0.32
UA_HARMAN_BASLANGIC = "2026-12-21"   # canlı günlerde bu tarihten başlayarak; önceki günler yayımlandıkları yüzdeyle kalır


def harman_agirligi(tarih, tur):
    """O günün gerçek baremli seçimlerinde kullanılacak harman ağırlığı; harman kuralına girmeyen günde None."""
    return UA_HARMAN_AGIRLIK if tur == "canli" and tarih >= UA_HARMAN_BASLANGIC else None


def site_baremleri(conn, tarih, tur="canli"):
    """O gün seçimlerde kullanılacak bahis sitesi baremleri: {(mac_id, oyuncu_id, istatistik): {'cizgi', 'ust', 'alt', 'zaman'}}

    'ust' ve 'alt' o tarafın oranıdır. Gün gerçek barem kuralına girmiyorsa (geriye dönük gün, başlangıç tarihinden önceki
    gün) ya da o günün baremi henüz çekilmemişse boş sözlük döner; o zaman seçimler sezon ortalamasından baremle yapılır.
    """
    if tur != "canli" or tarih < UA_BAREM_BASLANGIC:
        return {}
    return {(s["mac_id"], s["oyuncu_id"], s["istatistik"]): {"cizgi": float(s["cizgi"]), "ust": float(s["oran_1"]), "alt": float(s["oran_2"]), "zaman": s["cekim_zamani"]}
            for s in conn.execute("""SELECT mac_id, oyuncu_id, istatistik, cizgi, oran_1, oran_2, cekim_zamani FROM oyuncu_barem
                                     WHERE tarih = ? AND oyuncu_id IS NOT NULL AND oran_1 > 1 AND oran_2 > 1""", (tarih,))}


def barem_olasiligi(sezon, tahmin, sapma, cizgi):
    """Baremin kendiliğinden verdiği üst olasılığı: model sezon ortalamasını aynen tahmin etseydi (varyans ortalamayla orantılı)."""
    return ust_alt.ust_olasiligi(float(sezon), sapma * math.sqrt(sezon / tahmin) if tahmin > 0 else sapma, cizgi)


UA_BANTLARI = (58, 65, 75, 101)      # güven yüzdesi bantları: 58–64, 65–74, 75 ve üstü


def ua_bandi(olasilik):
    return max(i for i, alt in enumerate(UA_BANTLARI[:-1]) if olasilik >= alt)


def ust_alt_secimleri(df, puanli=False, yalniz_oynayanlar=False, fark_sirasi=True, baremler=None, istatistikler=None, harman=None):
    """Günün üst ve alt seçimleri: olasılığı eşiği geçen adaylar arasından, taraf başına en çok UA_ADET oyuncu.

    fark_sirasi=True ise adaylar modelin kattığı farka göre sıralanır ve farkı sıfırdan büyük olmayanlar alınmaz;
    False ise eski kural geçerlidir (en yüksek olasılık önce). Her kayıtta 'fark' (yüzde puanı) bulunur.

    baremler (site_baremleri) boş değilse çizgi bahis sitesinin baremidir ve yalnızca baremi olan oyuncu / istatistik aday
    olur; 'fark' modelin olasılığı ile oranların söylediği olasılığın farkıdır ve sıralama her zaman farka göredir. Bu
    kayıtlarda ayrıca 'oran' (seçilen tarafın oranı) ve 'site' (oranların o tarafa verdiği olasılık, yüzde) bulunur.
    Gerçekleşen değer bareme eşitse (tam sayı barem) bahis iade edilir: 'tuttu' None, 'itme' True olur ve sayılmaz.

    istatistikler (secim_istatistikleri) aday olabilen istatistikleri verir; verilmezse UA_ISTATISTIKLERI'nin hepsi.

    harman (harman_agirligi) verilirse gerçek baremli kayıtlara 'yuzde' eklenir: sayfada gösterilen, sitenin olasılığıyla
    harmanlanmış yüzde. 'olasilik' modelin ham olasılığı olarak kalır.

    puanli=True ise her seçime sonuç eklenir: 'gercek' (gerçekleşen değer), 'tuttu' (1 / 0) ve 'bitti' (maçın sonucu
    işlendi mi). Oyuncu oynamadıysa 'gercek' ve 'tuttu' None kalır. yalniz_oynayanlar=True seçimi yalnızca gerçekleşen
    değeri olan oyuncular arasından yapar: geriye dönük günlerde o gün kimin oynamayacağı (sakatlık) bilgisi
    tahminde yoktur, canlı günde ise vardır; bu süzme ikisini benzer kılar.
    """
    if yalniz_oynayanlar and not df.empty:
        df = df[df["gerceklesen"].notna()]
    if df.empty:
        return []
    t, u, g, so, gr = (df.pivot(index="oyuncu_id", columns="istatistik", values=k) for k in ("tahmin", "ust", "guven", "sezon_ort", "gerceklesen"))
    bilgi = df[df["istatistik"] == "sayi"].set_index("oyuncu_id")
    biten_maclar = set(df.loc[df["gerceklesen"].notna(), "mac_id"])
    adaylar = []
    for kimlik in bilgi.index:
        b = bilgi.loc[kimlik]
        if pd.isna(b["dakika"]) or b["dakika"] < UA_MIN_DAKIKA:
            continue
        for ist, en_kucuk in (UA_ISTATISTIKLERI if istatistikler is None else istatistikler).items():
            if pd.isna(u.loc[kimlik, ist]) or g.loc[kimlik, ist] < UA_MIN_GUVEN:
                continue
            site = baremler.get((b["mac_id"], kimlik, ist)) if baremler else None
            if baremler:
                if site is None:
                    continue
                cizgi = site["cizgi"]
            else:
                sezon = sum(so.loc[kimlik, p] for p in config.BIRLESIK.get(ist, (ist,)))
                if pd.isna(sezon):
                    continue
                cizgi = math.floor(sezon) + 0.5
            if cizgi < en_kucuk:
                continue
            tahmin = float(t.loc[kimlik, ist])
            sapma = (float(u.loc[kimlik, ist]) - tahmin) / config.ARALIK_Z
            p = ust_alt.ust_olasiligi(tahmin, sapma, cizgi)
            # p0: ölçüt olasılığı. Gerçek baremde oranların söylediği üst olasılığı, yoksa baremin kendiliğinden verdiği.
            p0 = (1 / site["ust"]) / (1 / site["ust"] + 1 / site["alt"]) if site else barem_olasiligi(sezon, tahmin, sapma, cizgi)
            taraf, olasilik, fark = ("ust", p, p - p0) if p >= 0.5 else ("alt", 1 - p, p0 - p)
            kayit = {"oyuncu": b["isim"], "takim": b["takim"], "mac": b["mac"], "ist": ist, "cizgi": cizgi, "taraf": taraf,
                     "olasilik": round(100 * olasilik), "fark": round(100 * fark), "tahmin": round(tahmin, 1), "guven": round(float(g.loc[kimlik, ist]))}
            if site:
                kayit.update({"oran": round(site[taraf], 2), "site": round(100 * (p0 if taraf == "ust" else 1 - p0))})
                if harman is not None:
                    kayit["yuzde"] = round(100 * (olasilik - (1 - harman) * fark))        # site + harman × (model − site)
            if puanli:
                gercek = gr.loc[kimlik, ist]
                oynadi = not pd.isna(gercek)
                itme = oynadi and float(gercek) == cizgi
                kayit.update({"gercek": int(gercek) if oynadi else None, "bitti": b["mac_id"] in biten_maclar,
                              "tuttu": int((float(gercek) > cizgi) == (taraf == "ust")) if oynadi and not itme else None})
                if itme:
                    kayit["itme"] = True
            adaylar.append((olasilik, kimlik, kayit, fark))
    fark_sirasi = fark_sirasi or bool(baremler)
    olcut = 3 if fark_sirasi else 0          # sıralama ölçütü: fark ya da olasılık
    uygun = [a for a in adaylar if a[0] >= UA_MIN_OLASILIK and (a[3] > 0 or not fark_sirasi)]
    secilen = []
    for taraf in ("ust", "alt"):
        gorulen = set()
        for _, kimlik, kayit, _ in sorted((a for a in uygun if a[2]["taraf"] == taraf), key=lambda a: -a[olcut]):
            if kimlik not in gorulen:
                gorulen.add(kimlik)
                secilen.append(kayit)
                if len(gorulen) == UA_ADET:
                    break
    return secilen


def _tahminler(conn, tarih, tur):
    return pd.DataFrame([dict(s) for s in conn.execute("""
        SELECT th.oyuncu_id, th.mac_id, th.istatistik, th.tahmin, th.alt, th.ust, th.guven, th.gerceklesen, th.calistirma,
               json_extract(th.girdiler, '$.duzeltilmis_dakika') AS dakika, json_extract(th.girdiler, '$.sezon_ort') AS sezon_ort,
               o.isim, o.pozisyon, tk.kisaltma AS takim, d.kisaltma || ' @ ' || e.kisaltma AS mac, m.baslama_utc
        FROM tahminler th JOIN oyuncular o USING (oyuncu_id) JOIN maclar m USING (mac_id)
        JOIN takimlar e ON e.takim_id = m.ev_takim_id JOIN takimlar d ON d.takim_id = m.dep_takim_id
        LEFT JOIN takimlar tk ON tk.takim_id = o.takim_id
        WHERE th.tarih = ? AND th.tur = ?""", (tarih, tur))])


def gun_belgesi(conn, tarih):
    df = _tahminler(conn, tarih, "canli")
    if df.empty:
        return None
    ilk_bes = {(s["mac_id"], s["oyuncu_id"]): s["durum"] for s in conn.execute(
        "SELECT mac_id, oyuncu_id, durum FROM ilk_bes_beklenti WHERE pozisyon IS NOT NULL AND kadro_durumu = 'Active'")}
    durum = {s["oyuncu_id"]: s["durum"] for s in conn.execute("SELECT oyuncu_id, durum FROM sakatliklar WHERE cekim_tarihi = ? AND oyuncu_id IS NOT NULL ORDER BY kaynak", (tarih,))}
    maclar = []
    for (mac_id, mac, basla), g in df.groupby(["mac_id", "mac", "baslama_utc"], sort=False):
        t = g.pivot(index="oyuncu_id", columns="istatistik", values="tahmin")
        u = g.pivot(index="oyuncu_id", columns="istatistik", values="ust")
        sapma = lambda kimlik, k: round(float((u.loc[kimlik, k] - t.loc[kimlik, k]) / config.ARALIK_Z), 2)     # üst / alt hesabı için
        bilgi = g[g["istatistik"] == "sayi"].set_index("oyuncu_id")
        oyuncular = []
        for kimlik in bilgi.sort_values(["takim", "dakika"], ascending=[True, False]).index:
            b = bilgi.loc[kimlik]
            oyuncular.append({
                "isim": b["isim"], "takim": b["takim"], "poz": b["pozisyon"] or "", "dk": round(b["dakika"], 1), "guven": round(b["guven"]),
                **{k: round(float(t.loc[kimlik, k]), 1) for k in config.ISTATISTIKLER},
                "sp": {k: sapma(kimlik, k) for k in config.ISTATISTIKLER},                                   # standart sapmalar
                "b": {k: [round(float(t.loc[kimlik, k]), 1), sapma(kimlik, k)] for k in config.BIRLESIK},    # birleşik değerler: [tahmin, sapma]
                "not": " · ".join(x for x in (("ilk beş" + (" (kesin)" if ilk_bes[(mac_id, kimlik)] == "Confirmed" else "")) if (mac_id, kimlik) in ilk_bes else "",
                                              durum.get(kimlik, "")) if x)})
        maclar.append({"mac_id": mac_id, "mac": mac, "baslama_utc": basla, "tur": "kesin" if (g["calistirma"] == "mac_oncesi").all() else "ön",
                       "oyuncular": oyuncular})
    maclar.sort(key=lambda m: (m["baslama_utc"] or "", m["mac_id"]))
    baremler = site_baremleri(conn, tarih)
    belge = {"tarih": tarih, "guncelleme": veritabani.simdi_utc(), "oyuncu_sayisi": int(df["oyuncu_id"].nunique()),
             "ust_alt": ust_alt_secimleri(df, fark_sirasi=fark_sirasi_mi(tarih, "canli"), baremler=baremler, istatistikler=secim_istatistikleri(tarih, "canli"),
                                          harman=harman_agirligi(tarih, "canli")),
             "maclar": maclar}
    if baremler:         # sayfa açıklamayı buna göre yazar: seçimler bahis sitesinin baremiyle yapıldı; baremlerin alındığı an
        belge["ua_barem"] = {"zaman": max(b["zaman"] for b in baremler.values()), "adet": len(baremler),
                             "saglayici": conn.execute("SELECT MAX(saglayici) FROM oyuncu_barem WHERE tarih = ?", (tarih,)).fetchone()[0]}
    return belge


def gecmis_ust_alt(conn, tarih, tur):
    """O günün üst / alt seçimleri sonuçlarıyla. Canlı günde sayfada gösterilen seçimlerin aynısıdır (bütün tahminler arasından)."""
    return ust_alt_secimleri(_tahminler(conn, tarih, tur), puanli=True, yalniz_oynayanlar=(tur != "canli"), fark_sirasi=fark_sirasi_mi(tarih, tur),
                             baremler=site_baremleri(conn, tarih, tur), istatistikler=secim_istatistikleri(tarih, tur),
                             harman=harman_agirligi(tarih, tur))


def gecmis_belgesi(conn, tarih, tur, ua=None):
    df = _tahminler(conn, tarih, tur)
    p = df[df["gerceklesen"].notna()] if not df.empty else df
    if p.empty:
        return None
    hata = {}
    for ist in OZET_ISTATISTIKLERI:
        x = p[p["istatistik"] == ist]
        hata[ist] = [round(float((x["tahmin"] - x["gerceklesen"]).abs().mean()), 2), round(float((x["sezon_ort"] - x["gerceklesen"]).abs().mean()), 2)]
    ua = gecmis_ust_alt(conn, tarih, tur) if ua is None else ua
    puanli = [x for x in ua if x["tuttu"] is not None]
    return {"tarih": tarih, "tur": tur, "oyuncu_sayisi": int(p["oyuncu_id"].nunique()), "mac_sayisi": int(p["mac_id"].nunique()), "hata": hata,
            "ust_alt": ua, "ua_puanli": len(puanli), "ua_tutan": sum(x["tuttu"] for x in puanli)}


def hazirla(conn):
    """Dosyaları yazar; aktarılacak belgelerin listesini döndürür: [{'collection', 'doc_id', 'dosya'}, ...]"""
    KLASOR.mkdir(exist_ok=True)
    yazilacak = []

    def yaz(ad, collection, doc_id, belge):
        yol = KLASOR / ad
        yol.write_text(json.dumps(belge, ensure_ascii=False), encoding="utf-8")
        yazilacak.append({"collection": collection, "doc_id": doc_id, "dosya": str(yol)})

    bugun = conn.execute("SELECT MAX(tarih) FROM tahminler WHERE tur = 'canli'").fetchone()[0]

    gunler = {}
    for tur in ("geri_test", "canli"):           # canlı tahmini olan günde canlı olan kullanılır
        for s in conn.execute("SELECT DISTINCT tarih FROM tahminler WHERE tur = ? AND gerceklesen IS NOT NULL", (tur,)):
            gunler[s[0]] = tur
    ua_gecmis = {"ust": [0, 0], "alt": [0, 0], "gun": 0}          # taraf: [sonuçlanan seçim sayısı, tutan]
    ua_canli = {"ust": [0, 0], "alt": [0, 0], "gun": 0}           # aynısı, yalnızca maçtan önce yayımlanan (canlı) günler için
    ua_site = {"ust": [0, 0], "alt": [0, 0], "gun": 0}            # aynısı, yalnızca bahis sitesinin baremiyle yapılan seçimler için
    ua_bant = {}                                                   # (taraf, güven bandı): [sonuçlanan seçim sayısı, tutan]
    for tarih in sorted(gunler)[-GECMIS_GUN:]:
        ua = gecmis_ust_alt(conn, tarih, gunler[tarih])
        puanli = [x for x in ua if x["tuttu"] is not None]         # oynamayan oyuncunun seçimi sayılmaz
        for sayac in (ua_gecmis, ua_canli) if gunler[tarih] == "canli" else (ua_gecmis,):
            sayac["gun"] += bool(puanli)
            for x in puanli:
                sayac[x["taraf"]][0] += 1
                sayac[x["taraf"]][1] += x["tuttu"]
        siteli = [x for x in puanli if "oran" in x]
        ua_site["gun"] += bool(siteli)
        for x in siteli:
            ua_site[x["taraf"]][0] += 1
            ua_site[x["taraf"]][1] += x["tuttu"]
        for x in puanli:
            b = ua_bant.setdefault((x["taraf"], ua_bandi(x["olasilik"])), [0, 0])
            b[0] += 1
            b[1] += x["tuttu"]
        belge = gecmis_belgesi(conn, tarih, gunler[tarih], ua)
        if belge:
            yaz(f"gecmis_{tarih}.json", "gecmis", tarih, belge)

    # Bugünün her üst / alt seçimine, geçmişte aynı tarafta ve aynı güven bandındaki seçimlerin tutma oranını ekle. Harmanlı
    # yüzde gösterilen seçimlerde yalnızca gerçek baremli günlerin aynı tarafına bakılır: bantlar çoğunlukla sezon
    # ortalamasından barem ile oynanan günlerden gelir ve gerçek bareme karşı fazla iyimserdir.
    gun = gun_belgesi(conn, bugun) if bugun else None
    if gun:
        for x in gun["ust_alt"]:
            n, tutan = ua_site[x["taraf"]] if "yuzde" in x else ua_bant.get((x["taraf"], ua_bandi(x["olasilik"])), (0, 0))
            x["gecmis_n"], x["gecmis_oran"] = n, (round(100 * tutan / n) if n >= 15 else None)
        yaz(f"gun_{bugun}.json", "gunler", bugun, gun)
    ua_gecmis["bantlar"] = [{"taraf": t, "alt": UA_BANTLARI[b], "ust": UA_BANTLARI[b + 1] - 1, "secim": n, "tutan": k} for (t, b), (n, k) in sorted(ua_bant.items())]

    model = {}
    for ist in OZET_ISTATISTIKLERI:
        r = conn.execute("""
            SELECT AVG(ABS(hata)) AS m, AVG(ABS(json_extract(girdiler, '$.sezon_ort') - gerceklesen)) AS o, COUNT(*) AS n
            FROM tahminler WHERE tur = 'geri_test' AND istatistik = ? AND gerceklesen IS NOT NULL""", (ist,)).fetchone()
        if r["n"]:
            model[ist] = {"hata": round(r["m"], 2), "olcut": round(r["o"], 2), "iyilesme": round(100 * (1 - r["m"] / r["o"]), 1), "n": r["n"]}
    yaz("ozet.json", "site", "ozet", {
        "bugun": bugun, "guncelleme": veritabani.simdi_utc(), "model": model,
        "gecmis": {"gun": len(gunler)},
        "ust_alt_gecmis": ua_gecmis,
        "ust_alt_canli": ua_canli,
        "ust_alt_site": ua_site,
        "acik_etkenler": [ad for ad, a in config.ETKENLER.items() if a["acik"]]})
    (KLASOR / "yazilacaklar.json").write_text(json.dumps(yazilacak, ensure_ascii=False, indent=1), encoding="utf-8")
    return yazilacak


if __name__ == "__main__":
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    baglanti = veritabani.baglan()
    liste = hazirla(baglanti)
    baglanti.close()
    print(f"{len(liste)} belge hazırlandı: {KLASOR}")
