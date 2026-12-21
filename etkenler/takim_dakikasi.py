"""Takım dakikasını denkleştirme: beklenen dakikayı düzeltir.

Bir maçta takımın dağıtacağı dakika bellidir (5 × 48). Oyuncuların beklenen dakikaları ise tek tek, kendi geçmişlerinden
hesaplanır. Bu gece oynayabilecek rotasyon oyuncularının beklenen dakikaları toplamı olağandan düşükse (eksik çoksa)
kalanlar daha çok, yüksekse (kadro tamsa) daha az oynar:

    çarpan = (olağan toplam / bu gecenin toplamı) ^ güç

Rotasyon oyuncusu: takımının son 5 maçından en az birinde oynamış ve bu gece "Out" olmayan. Güç 1'den çok küçüktür; açığın
bir kısmını zaten rotasyon dışından gelenler kapatır. Hangi oyuncunun yokluğunun kime yaradığına bakan eksik_dakika ve
kullanim etkenlerinden farkı, az maçlık "onsuz" verisine dayanmamasıdır.

21 Aralık 2026 ölçümü (güç 0,25; sayı tahmininin ortalama mutlak hatasındaki değişim): canlı günler, 6 Aralık'a kadar
−0,023 ± 0,011, 7–20 Aralık −0,025 ± 0,013; yöntem seçilirken bakılmayan 25 Ekim – 22 Kasım, kutu skorundan eksik
bilgisiyle −0,034 ± 0,009. Dakika hatası da düştü; ribaund ve asistte etki küçük, yönü aynı.
"""
import config
from etkenler import EtkenSonucu, beklenen_dakika, veri_yok


def takim_toplami(baglam, takim_id):
    """Bu gece oynayabilecek rotasyon oyuncularının beklenen dakikaları toplamı ve oyuncu sayısı."""
    anahtar = ("takim_dakikasi", takim_id)
    if anahtar not in baglam.onbellek:
        son_maclar = baglam.takim_maclari[takim_id][-config.ROTASYON_PENCERE:]
        dakikalar = [beklenen_dakika(baglam.oyuncu_kayitlari[kimlik])[0] for kimlik, o in baglam.oyuncular.items()
                     if o["takim_id"] == takim_id and baglam.sakatlik.get(kimlik) != "Out" and any((kimlik, m) in baglam.dakika for m in son_maclar)]
        baglam.onbellek[anahtar] = (sum(dakikalar), len(dakikalar))
    return baglam.onbellek[anahtar]


def hesapla(oyuncu, mac, istatistik, baglam):
    if oyuncu.takim_id not in baglam.sakatlik_takimlari:
        return veri_yok("takım için sakatlık verisi yok")
    toplam, sayi = takim_toplami(baglam, oyuncu.takim_id)
    if toplam < config.TAKIM_DAKIKA_EN_AZ:
        return veri_yok(f"rotasyon bilgisi eksik ({sayi} oyuncu, {toplam:.0f} dk)")
    return EtkenSonucu((config.TAKIM_DAKIKA_REFERANS / toplam) ** config.TAKIM_DAKIKA_GUC, True, sayi,
                       f"oynayabilecek {sayi} oyuncunun beklenen dakikası toplam {toplam:.0f} (olağan {config.TAKIM_DAKIKA_REFERANS:.0f})")
