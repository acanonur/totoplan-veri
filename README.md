# Toto Plan veri hattı / Toto Plan data pipeline

Türkçe önce, İngilizce aşağıda. / Turkish first, English below.

---

## Türkçe

### Bu klasör ne işe yarar?

Uygulama her açılışta tek bir dosya okur: `bulten.json`. Bu klasördeki kod o
dosyayı üretir. Dosyada açık Spor Toto bülteni (15 maç), kapanış saati, oyun
yüzdeleri, olasılıklar, tahmini ciro ve devreden tutar bulunur.

Kod yalnızca Python 3.11+ standart kütüphanesini kullanır; `pip install`
gerekmez. Testler ağa çıkmaz.

### Dosyalar

| Yol | Ne |
|---|---|
| `run.py` | Giriş noktası (`bulten.json`). |
| `run_results.py` | Skor ve sonuç adımının giriş noktası (`results.json`). |
| `run_nordic.py` | Norveç ve Finlandiya adımının giriş noktası. |
| `nordic/`, `nordic_data/` | Norveç ve Finlandiya: ülke anahtarı (`nordic/config.json`), elle yazılan kuponlar, kod. |
| `totoplan_data/` | Kod: `sources/` (operatör, oyun yüzdeleri, oranlar, canlı skor), `teammap.py`, `build.py`, `schedule.py`, `state.py`, `validate.py`, `http.py`, `results*.py`. |
| `team_map.json` | Takım adı eşleştirme listesi (elle bakılır). |
| `github/workflows/bulten.yml` | GitHub Actions şablonu (`.github/workflows/` altına taşınacak). |
| `cloudflare/` | İsteğe bağlı: tam zamanında tetikleyen ücretsiz Cloudflare Worker. |
| `tests/` | `unittest` testleri ve küçültülmüş kayıtlı veriler. |
| `SOURCES.md` | Kaynaklar, adresler, kontrol tarihleri, hukuki notlar. |

### Kurulum (sahip için adımlar)

1. GitHub'da **herkese açık (public)** bir depo açın. Adı `totoplan-veri` olsun.
   (Pages özelliği özel depoda ücretli planı ister; uygulama deposu özel olduğu
   için veri ayrı bir depoda durur.)
2. Bu klasörün **içindekileri** yeni deponun köküne kopyalayın (`run.py`,
   `totoplan_data/`, `team_map.json`, `tests/`, ...).
3. `github/workflows/` klasörünü `.github/workflows/` olarak taşıyın.
   (Sonuçta `.github/workflows/bulten.yml` olmalı; boş kalan `github/` klasörünü silin.)
4. Depoda **Settings → Pages → Build and deployment → Source: GitHub Actions**
   seçin.
5. İsteğe bağlı: **Settings → Secrets and variables → Actions → New repository
   secret** ile `ODDS_API_KEY` ekleyin (The Odds API anahtarı). Anahtar olmadan da
   çalışır; iddaa oranları anahtarsızdır.
6. **Actions → bulten → Run workflow** ile bir kez elle çalıştırın. Elle çalıştırma
   (`force` kutusu varsayılan olarak işaretli) her zaman işi yapar ve içerik aynı olsa
   da yayınlar (`--force`).
7. Şu adresi açıp kontrol edin:
   `https://acanonur.github.io/totoplan-veri/v1/bulten.json`
8. Adres farklıysa (başka kullanıcı adı ya da depo adı), her uygulamadaki iki sabiti
   de değiştirin: `BULLETIN_URL` ve `RESULTS_URL` (Android `BulletinClient.kt`),
   `bulletinURL` ve `resultsURL` (iOS `BulletinClient.swift`).
   Ayrıca `http.py` içindeki `USER_AGENT` ve `cloudflare/wrangler.toml` içindeki
   adresi güncelleyin.

Maliyet: herkese açık depoda GitHub Actions ve Pages ücretsizdir. Cloudflare
Worker ücretsiz katmanda çalışır.

### `results.json`: skorlar ve 1-0-2 sonuçları

Aynı iş akışındaki ikinci adım (`Build results.json`, `run_results.py`)
`https://acanonur.github.io/totoplan-veri/v1/results.json` dosyasını yayınlar.
Bu adım bülteni etkilemez: hata verirse bülten yine yayınlanır
(`continue-on-error`). `data/state.json` dosyasını yalnızca okur.

* Kesin işareti (1-0-2) yalnızca **resmî operatör** (Spor Toto) belirler
  (`official: true`). Canlı skor ve geçici maç sonu Bilyoner'in canlı skor
  adresinden gelir (`official: false`); operatör farklı derse operatörünki geçerlidir.
* Durumlar: `NS` başlamadı, `LIVE` canlı, `FT` bitti. Dakika yazılmaz.
* Kapanışı 35 günden yeni programlar tutulur (en çok 12). Sınır 256 KB.
* Kaynak ancak gerekince sorulur: maç başlamadan 5 dakika önceye kadar hiç istek
  yoktur (iki istisna: maç numaraları henüz bilinmeyen program için operatör sorulur;
  biten program, 48 saat boyunca her çift UTC saatte bir kez yeniden sorulur).
  Çalıştırma başına en çok 4 canlı skor ve 6 operatör isteği.
* Dosya yalnızca içerik değişince yazılır; maç oynanırken `generated_at` en az
  30 dakikada bir yenilenir (canlı skor kaynağı yanıt vermiyorsa yenilenmez).
  `--force` (elle çalıştırma) her zaman yayınlar.
* Uzatma ya da penaltı olabilen maçlarda (kupa, eleme, play-off, UEFA) geçici sonuç
  yayınlanmaz: maç, operatör işareti verene kadar `LIVE` kalır.
* Operatörün işareti, noter çekilişi değilse, başlamadan 100 dakika geçmeden kabul edilmez.
* Geçersiz bir belge asla yazılmaz (çıkış kodu 2), eski dosya kalır.

Şema (sürüm 1). Uygulama tanımadığı alanları yok sayar; dosyada olmayan program
"henüz sonuç yok" demektir.

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-26T17:35:12Z",
  "live_windows": [{"from": "2026-12-26T12:25:00Z", "to": "2026-12-26T20:00:00Z"}],
  "programs": [
    {"program_no": 376, "season": "2026-2027", "week": 24,
     "closes_at": "2026-12-26T12:25:00Z", "state": "running", "round_id": 1552,
     "matches": [
       {"no": 1, "home": "…", "away": "…", "kickoff": "2026-12-26T12:30:00Z",
        "status": "FT", "home_goals": 1, "away_goals": 0, "result": "1",
        "official": false, "postponed": false, "drawn": false, "extra_time": false,
        "changed_at": "2026-12-26T14:20:00Z"}
     ]}
  ]
}
```

| Alan | Anlamı |
|---|---|
| `state` | `upcoming` (hiçbir maç başlamadı), `running`, `final` (15 maçın hepsi resmî). |
| `matches` | Her programda tam 15 maç, `no` 1..15. Programlar `closes_at`'e göre yeniden eskiye. |
| `round_id` | Operatörün tur numarası (varsa); durum dosyası kaybolursa operatörü sormaya yeter. |
| `home_goals`, `away_goals` | 90 dakikanın skoru. İkisi birlikte sayı ya da `null`. |
| `result` | `"1"` ev sahibi, `"0"` beraberlik, `"2"` deplasman; yalnız `FT` iken. |
| `drawn` | İşaret noter çekilişiyle belirlendi; skor yok. |
| `postponed` | Ertelendi, yarıda kaldı ya da iptal edildi, henüz karar yok (`NS`). |
| `extra_time` | Normal süre bitti, oyun sürüyor (kupa); skor 90 dakikadan kalır (bilinmiyorsa `null`), operatör karar verir. |
| `changed_at` | Durum, skor ya da işaretin son değiştiği an; hiç olmadıysa `null`. |
| `live_windows` | Maç oynanması beklenen aralıklar (başlama − 5 dk .. + 3 saat); Cloudflare Worker kullanır. |

Operatör bir işareti skorsuz ve çekiliş işareti olmadan verirse (görülmedi) maç
yine `FT`, `official` olur ve skor `null` kalır.

### Çalışma sıklığı

GitHub cron'u her 15 dakikada uyanır; **kod** bültende işin yapılıp yapılmayacağına karar verir
(sonuç adımı her çalıştırmada çalışır ve gerekmiyorsa istek göndermez). Site, `results.json`
ya da bir Norveç/Finlandiya dosyası değiştiğinde de (ya da son yayın başarısız olduğu için eski
kaldıysa) commit edilip yayınlanır:

* Kapanışa 36 saat kala ile kapanıştan 3 saat sonra arası: 15 dakikada bir.
* Diğer zamanlar: 2 saatte bir.
* Her gün 07:07 UTC (10:07 TSİ, yeni program açılışı): zorunlu çalıştırma.

Yayın, içerik değiştiyse yapılır (`generated_at` hariç özet karşılaştırılır) ya da
son yayından 6 saat geçtiyse (kalp atışı); `force` işaretli elle çalıştırma her zaman yayınlar. Yalnızca yayınlanan değişiklikler commit edilir
(`site/` ve `data/`: arşiv ve durum dosyaları). Kalp atışı sayesinde en az 6 saatte bir commit olur;
bu, GitHub'ın herkese açık depolarda 60 gün hareketsiz kalan zamanlanmış işleri kapatmasını önlemelidir.
GitHub, GITHUB_TOKEN ile yapılan commit'lerin hareket sayılıp sayılmadığını belgelemediği için iş akışı
ayrıca her pazartesi sabahı kendini "enable" API'siyle yeniden etkinleştirir (yaygın keepalive yöntemi).
Kapının zaman damgaları (son çalışma, son oran zamanı, sonuç denemeleri) her çalıştırmada değişir;
bunlar git'e değil GitHub Actions önbelleğine yazılır, böylece 2 saatlik kapı commit gerektirmeden
çalışır. Önbellek silinirse git'teki kopya kullanılır ve sonraki çalıştırma bir kez tam veri çeker.
İş akışı yine de kapanırsa (ör. uzun bir aradan sonra) Actions sekmesinden yeniden etkinleştirin.

### İsteğe bağlı: tam zamanında tetikleme (Cloudflare)

GitHub'ın zamanlayıcısı "en iyi çaba" ile çalışır; bir ölçümde ortanca gecikme 26
dakika, en çok 10 saat oldu. Bu sorun olursa:

1. Bir Cloudflare hesabı açın (ücretsiz), `npm i -g wrangler` kurun.
2. `cloudflare/wrangler.toml` içindeki `GITHUB_REPO` ve `BULTEN_URL` değerlerini
   kontrol edin.
3. GitHub'da bir **fine-grained token** üretin: yalnızca bu depo, yalnızca
   **Actions: Read and write** depo izni (`workflow_dispatch` bunu ister; bu izin
   depodaki dosyaları değiştiremez). Sonra: `npx wrangler secret put GITHUB_TOKEN`.
4. `cd cloudflare && npx wrangler deploy`.

`wrangler` yerine Cloudflare panelinden de kurulabilir: `worker.js` içeriğiyle bir
Worker oluşturun; **Settings → Variables and Secrets** altında `GITHUB_REPO` ve
`BULTEN_URL` (metin) ile `GITHUB_TOKEN` (gizli) ekleyin; **Settings → Triggers**
(panelde “Trigger Events” adıyla da görünebilir) altında `*/5 * * * *` zamanlamasını ekleyin.

Worker her 5 dakikada yayınlanmış `bulten.json` ve `results.json` dosyalarını okur
ve gerekiyorsa `bulten.yml` iş akışını `workflow_dispatch` ile `force=false` olarak
başlatır; bültende işi yine `run.py`'nin kapısı belirler. `results.json` içindeki bir
canlı aralıkta her 5 dakikada tetik gönderir; onun dışında eski kurallar geçerlidir
(15 dakika / 2 saat / her gün 07:00 UTC). `results.json` adresi `BULTEN_URL` ile aynı
klasördür (gerekirse `RESULTS_URL` değişkeni); okunamazsa canlı tetik gönderilmez. Token eksik ya da geçersizse çalıştırma Cloudflare panelinde hata olarak
görünür. GitHub'ın kendi zamanlayıcısı yedek olarak çalışmaya devam eder. Bu adım
**zorunlu değildir**.

**Daha önce kurulmuş Worker'ı güncellemek** (panelden): Worker'ı açın → kodu düzenleyin,
yeni `worker.js` içeriğini yapıştırın → **Deploy** → **Settings → Triggers** altında
zamanlamayı `*/5 * * * *` yapın. Yeni değişken gerekmez. (`wrangler` ile:
`cd cloudflare && npx wrangler deploy`.) Güncellemezseniz eski Worker kapanıştan
3 saat sonrasına kadar 15 dakikada bir, sonrasında 2 saatte bir tetikler; yani maçlar
sırasında `results.json` çoğunlukla 2 saatte bir (artı GitHub'ın kendi zamanlayıcısı)
yenilenir. Yeni kod yapıştırılıp cron `*/15` kalırsa canlı maçlarda 15 dakikada bir
tetik gider.

Veri deposu kodun kendi kopyasını kullanır: `run_results.py`, `totoplan_data/`,
`cloudflare/`, `tests/`, `README.md`, `SOURCES.md` ve iş akışı
(`.github/workflows/bulten.yml`) oraya da kopyalanmalıdır.

**Dikkat:** Norveç ve Finlandiya parçaları (`run_nordic.py`, `nordic/`, `nordic_data/`,
testleri, iş akışındaki "Nordic" adımları, `worker.js` içindeki Norveç bölümü ve bu
belgelerdeki bölümler) önce veri deposuna eklendi. Uygulama deposundaki `data-pipeline/`
klasöründe yoksalar o klasörü buraya kopyalamayın: iş akışındaki "Nordic" adımları ve
`worker.js` içindeki Norveç bölümü silinir, Norveç dosyaları da artık yenilenmez.

### Norveç ve Finlandiya

Aynı depo, Norveç ve Finlandiya uygulamaları için de dosya üretir:
`no/v1/coupons.json`, `no/v1/results.json` ve `fi/v1/` altında aynıları
(`run_nordic.py`, `nordic_data/`). Bu adım iş akışında Türkiye adımlarından sonra
çalışır; hata verse de Türkiye yayınını durdurmaz. Kaynak yanıt vermezse yarım dakika
sonra vazgeçer.

**Hangi ülkenin açık olduğu `nordic/config.json` dosyasında yazar.** Kapalı bir ülke için hiç
istek gönderilmez, dosyalarında yalnızca `"data": "off"` yazar.

* **Norveç** (28 Aralık 2026'dan beri açık): veri, operatörün kendi sitesinin de kullandığı,
  herkese açık ama belgelenmemiş bir adresten okunur. Bu konuda operatörle yapılmış bir
  anlaşma **yoktur** (`SOURCES.md`, bölüm 6). Operatör itiraz ederse Norveç'i hemen kapatın.
* **Finlandiya**: operatörün sayfası yazılı izin olmadan otomatik okunmaz (`SOURCES.md`,
  bölüm 7). İzin gelene kadar turları siz yazabilirsiniz; adımlar aşağıda, "Finlandiya'ya
  elle tur eklemek" başlığında.

**Bir ülkeyi kapatmak** (tarayıcıdan, programlama gerekmez; örnek Norveç):

1. github.com'da oturum açın, bu depoyu açın, `nordic` klasörüne ve `config.json`
   dosyasına tıklayın.
2. Sağ üstteki kaleme (**Edit this file**) tıklayın.
3. `"no"` ile başlayan satırda `"on"` yazan yeri `"off"` yapın. Tırnaklar kalsın, başka
   bir şeye dokunmayın. Satır şöyle olur:
   `"no": {"data": "off", "source": "norsk_tipping"},`
4. **Commit changes...** düğmesine basın. Açılan pencerede **Commit directly to the main
   branch** seçili olsun; **Commit changes** ile kaydedin.
5. Hemen etkili olsun diye **Actions → bulten → Run workflow** deyin ve yeşil **Run
   workflow** düğmesine basın. Bunu yapmazsanız bir sonraki çalıştırmada etkili olur
   (sakin günde birkaç saat sürebilir).
6. Yaklaşık 10 dakika sonra
   `https://acanonur.github.io/totoplan-veri/no/v1/coupons.json` adresini açın. `data`
   sözcüğünün karşısında `off` yazmalı. Uygulamalar, dosyayı bir sonraki okumalarında veri
   olmadığını görür.

Açmak için aynı yerde `"on"` yazın. Finlandiya'nın satırı `"fi"` ile başlar; orada
`"source": "manual"` yazdığı sürece yalnızca elle yazılan turlar yayınlanır.
Dosya bozulursa (tırnak ya da virgül eksikse) **iki ülke de kapalı sayılır**; nedeni,
çalıştırmanın **Build the Nordic files** adımının günlüğünde yazar. Dosya düzelince veri geri
gelir. Kapatmak yeni istekleri ve yayını durdurur; eski kopyalar `data/nordic/state.json`
içinde ve deponun geçmişinde kalır.

Cloudflare Worker'ı güncellerseniz (yukarıdaki adımlar) Norveç dosyalarına da bakar: saatte
bir, kupon kapanmadan önceki 3 saatte 15 dakikada bir, maç sırasında 5 dakikada bir tetikler.
Güncellemezseniz eskisi gibi çalışır, ama Norveç yalnızca Türkiye kurallarıyla başlayan
çalıştırmalarda yenilenir: sakin günde yaklaşık 2 saatte bir, yani canlı sonuçlar geç gelir.
Ayrıntılar: `nordic/README.md` ve `SOURCES.md` bölüm 6-7.

### Finlandiya'ya elle tur eklemek

Bir turu eklemek birkaç dakika sürer. Eklediğiniz tur, uygulamayı kullanan herkeste kendiliğinden
görünür; açık tur yokken uygulama bugünkü gibi çalışır (kullanıcı maçları kendisi yazar ya da
yapıştırır).

1. **Yalnızca ilk seferde:** yukarıdaki adımlarla `nordic/config.json` dosyasındaki Finlandiya
   satırını açın. Satır şöyle olur: `"fi": {"data": "on", "source": "manual"}`
2. github.com'da bu depoda `nordic` → `manual` → `fi.txt` dosyasını açın, sağ üstteki kaleme
   (**Edit this file**) tıklayın.
3. Turu **dosyanın en altına** yazın. Eski turlara dokunmayın, sonuçları için gerekiyorlar.
   Maçları kupondaki sırayla yazın: her satıra bir maç, iki takımın arasına da iki yanı boşluklu
   bir tire:

   ```
   round: 1
   name: Lauantaivakio 1
   closes: 2.1.2027 15:58
   matches: 13
   Arsenal - Brentford
   Chelsea - Everton
   (13 maçın hepsi)
   ```

   * `round` her turda yeni bir numaradır (1, 2, 3 ...). Sonradan değiştirmeyin, başka bir tura
     da vermeyin: uygulamalar turu bu numarayla tanır.
   * `closes` kapanıştır, **Finlandiya saatiyle**: gün.ay.yıl saat:dakika. Finlandiya kışın
     Türkiye'den bir saat geridedir, yazın saatler aynıdır.
   * `matches` kupondaki maç sayısıdır (10 ile 14 arası). Unutulan ya da fazla olan bir satır
     bununla anlaşılır.
   * Bir kolon 13 maçta 0,25, diğerlerinde 0,10 avro sayılır. Farklıysa `price: 0,20` gibi bir
     satır ekleyin.
   * Maç listesini sayfadan kopyalayıp yapıştırabilirsiniz. Baştaki sıra numaraları ve yalnızca
     sayı olan satırlar atlanır; lig, saat, kanal gibi başka yazıları silin. Her takım ayrı
     satırdaysa maçların sıra numaraları da olmalı.
   * **Oynanma yüzdesi ve ciro yazmayın** (onlar operatörün verisidir).
4. **Commit changes...** → **Commit directly to the main branch** → **Commit changes**.
5. **Actions → bulten → Run workflow** → yeşil **Run workflow**. Bir iki dakika sonra listenin en
   üstündeki çalıştırmaya tıklayın. Sayfanın altındaki **Norway and Finland** kutusunda ne
   okunduğu yazar: maç sayısı, kapanış günü ve saati, bütün maçlar. Hepsini kuponla
   karşılaştırın. Kutu hiç yoksa Finlandiya kapalıdır (1. adım).
6. Kutuda `WARNING: fi:` ile başlayan bir satır varsa bir yanlış var demektir. Neyin yanlış olduğu
   ve yeri orada yazar, örneğin `fi.txt satır 47` (satır numaraları dosyanın solunda görünür). O
   satırı düzeltip 4. ve 5. adımları tekrarlayın. Yanlışı olan yeni tur yayınlanmaz; daha önce
   yayınlanmış turlar olduğu gibi kalır.
7. Tur uygulamada yaklaşık bir saat içinde görünür. Finlandiya'yı yeni açtıysanız ilk turun
   görünmesi 6 saati bulabilir.
8. Maçlar bitince aynı turun altına doğru kolonu ekleyin: `row: 1X2 1X2 1X2 1X21` (sonucu belli
   olmayan maç için `?`), sonra 4. ve 5. adımları tekrarlayın. Uygulamadaki oynanan kuponlar
   isabetleri bundan hesaplar. Bu satır, kapanıştan en erken 100 dakika sonra kabul edilir.

Yayınlanmış bir turda kapanışı ya da bir takımın adını sonradan düzeltebilirsiniz; numara aynı
kalsın. Maçların çoğu yanlışsa tura yeni bir numara verin.

Bir turun satırlarını kapanışından 35 gün sonra silin. Daha önce silerseniz tur yayından kalkar,
oynanan kuponların sonucu gelmez ve kutuda bir uyarı görürsünüz. Tur yazmayı bırakırsanız
Finlandiya'nın satırını yeniden `"off"` yapın. Veikkaus yazılı izin verirse turlar otomatik
okunabilir: `SOURCES.md`, bölüm 7.

### Yerel çalıştırma ve test

```
python3 -m unittest -v                                   # testler (ağ yok)
python3 -I run.py --force --state /tmp/s.json --out /tmp/site --archive /tmp/a
python3 -I run_results.py --state /tmp/s.json --out /tmp/site
```

### Riskler

* Kaynaklar resmi API değildir; adresler veya alanlar değişebilir. Düzeltme burada
  yapılır, **uygulama güncellemesi gerekmez**. Bir kaynak çökerse uyarı verilir,
  diğerleri sürer. Operatör API'si çökerse ve eski dosya yoksa çalıştırma
  hata verir; eski dosya varsa o kalır.
* Sitelerin kullanım şartlarına saygı gösterin. İstekler düşük sıklıktadır: bülten
  için her bayi adresine günde en çok yaklaşık 100, Bilyoner ve operatöre yaklaşık
  200; maç günlerinde sonuç adımı canlı skor
  adresine ve operatöre ayrıca yaklaşık yüz-iki yüz istek ekler. iddaa.com üyelik
  sözleşmesi otomatik programları yasaklar (bkz. `SOURCES.md`, bölüm 5).
* Bahisçi veya bayi adı uygulamada, `bulten.json` ve `results.json` içinde yoktur.
* Üretilen yüzdeler tek bir havuzun değil, kaynakların hacme göre ağırlıklı ortalamasıdır.
  Ağırlıklar sabittir ve yaklaşık bir tahmindir, çünkü kaynaklar oynanma sayısı değil
  yalnızca yüzde yayımlar (ayrıntılar `SOURCES.md` dosyasında).

### `bulten.json` alanları (özet)

Şema v1: `schema`, `generated_at`, `next_check_after_s`, `notice_tr`,
`active_bulletins[]`. Her bültende `id`, `program_no`, `week`, `season`, `title`,
`opens_at`, `closes_at`, `status`, `is_default`, `estimated_turnover_try`,
`carryover_try`, `percentages_at`, `odds_at`, `matches[15]`. Her maçta `no`, `home`,
`away`, kısa adlar, `league`, `kickoff`, `cancelled`, `play_pct`, `prob`, `value`,
ek olarak `prob_src` (`odds` ya da boş) ve `play_pct_sources`. Oran yoksa `prob`,
`prob_src` ve `value` boştur (null); oynanma yüzdeleri olasılık yerine kullanılmaz.

`percentages_at` yüzdelerin en son **değiştiği** zamandır (okunduğu zaman değil);
böylece değişmeyen içerik yeni yayın sayılmaz.

---

## English

### What is this?

The app reads one file at launch: `bulten.json`. The code in this folder builds
it. It holds the open Spor Toto bulletin (15 matches), the closing time, play
percentages, probabilities, an estimated turnover and the carryover.

Python 3.11+ standard library only. No `pip install`. Tests never touch the
network.

### Files

| Path | What |
|---|---|
| `run.py` | Entry point for `bulten.json` (works with `python3 -I`). |
| `run_results.py` | Entry point for `results.json` (works with `python3 -I`). |
| `run_nordic.py` | Entry point for Norway and Finland (works with `python3 -I`). |
| `nordic/`, `nordic_data/` | Norway and Finland: the switch per country (`nordic/config.json`), typed coupons, code. |
| `totoplan_data/` | Code: `sources/` (operator, play percentages, odds, live scores), `teammap.py`, `build.py`, `schedule.py`, `state.py`, `validate.py`, `http.py`, `results*.py`. |
| `team_map.json` | Hand-kept team name map. |
| `github/workflows/bulten.yml` | GitHub Actions template (move to `.github/workflows/`). |
| `cloudflare/` | Optional free Worker that triggers on time. |
| `tests/` | `unittest` tests and trimmed recorded fixtures. |
| `SOURCES.md` | Sources, URLs, check dates, legal notes. |

### Owner steps

1. Create a **public** GitHub repo named `totoplan-veri`. (Pages on a private repo
   needs a paid plan, and the app repo is private.)
2. Copy the **contents** of this folder to the root of the new repo.
3. Move `github/workflows` to `.github/workflows` (so the file is
   `.github/workflows/bulten.yml`).
4. In the repo: **Settings → Pages → Source: GitHub Actions**.
5. Optional: add the secret `ODDS_API_KEY` (The Odds API). Without it the pipeline
   works; the primary odds source needs no key.
6. **Actions → bulten → Run workflow** once. A manual run (`force` is ticked by
   default) always does the work and publishes even when nothing changed.
7. Open `https://acanonur.github.io/totoplan-veri/v1/bulten.json` and check it.
8. If your URL differs, change the two constants of each app, `BULLETIN_URL` and
   `RESULTS_URL` (Android `BulletinClient.kt`), `bulletinURL` and `resultsURL` (iOS
   `BulletinClient.swift`), the `USER_AGENT` in `http.py` and the addresses in
   `cloudflare/wrangler.toml`.

Cost: free on a public repo (Actions and Pages). The Cloudflare Worker fits the
free tier.

### `results.json`: scores and 1-0-2 signs

A second step of the same workflow job (`Build results.json`, `run_results.py`)
publishes `https://acanonur.github.io/totoplan-veri/v1/results.json`. It cannot stop
the bulletin (`continue-on-error`), and it only reads `data/state.json`.

* Only the **official operator** (Spor Toto) decides a final sign (`official: true`).
  Running scores and a provisional end come from Bilyoner's live-score endpoint
  (`official: false`); where the operator says otherwise, the operator wins.
* Status: `NS` not started, `LIVE`, `FT` finished. There is no minute.
* Programmes that closed less than 35 days ago are kept, at most 12; cap 256 KB.
* A source is asked only when needed: nothing before 5 minutes ahead of a kick-off
  (two exceptions: the operator is asked for a programme whose match ids are not known
  yet, and again for a finished one, once per even UTC hour for 48 h). At most 4 live-score and 6 operator requests per run.
* The file is written only when its content changes; while matches run,
  `generated_at` is refreshed at least every 30 minutes (not while the live-score
  source is not answering). `--force` (a manual run) always publishes.
* Where extra time or penalties are possible (cup, knock-out, play-off, UEFA) there is
  no provisional result: the match stays `LIVE` until the operator gives the sign.
* An operator sign is not accepted before 100 minutes after kick-off unless it was
  drawn by notary.
* An invalid document is never written (exit code 2); the old file stays.

Schema version 1. An app ignores unknown fields; a programme missing from the file
means "no results yet".

| Field | Meaning |
|---|---|
| `schema_version`, `generated_at` | 1; UTC time the file was written. |
| `live_windows[]` | `{from, to}` in UTC, when a match is expected (kick-off − 5 min .. + 3 h), merged, at most 40. The Cloudflare Worker uses them. |
| `programs[]` | `program_no`, `season`, `week`, `closes_at`, `state`, `matches`; newest close first. |
| `round_id` | The operator's round number (when known); enough to ask the operator if the state is lost. |
| `state` | `upcoming` (no match started), `running`, `final` (all 15 official). |
| `matches[15]` | `no` 1..15 in programme order, `home`, `away`, `kickoff` (UTC). |
| `status` | `NS`, `LIVE` or `FT`. |
| `home_goals`, `away_goals` | The score of the 90 minutes; both numbers or both `null`. |
| `result` | `"1"`, `"0"` (draw), `"2"`; only with `FT`, else `null`. |
| `official` | The operator gave the sign. |
| `drawn` | The sign was drawn by notary; there is no score. |
| `postponed` | Postponed, interrupted or cancelled and not decided yet (status `NS`). |
| `extra_time` | Normal time is over and play goes on; the score stays that of the 90 minutes (`null` when unknown) and only the operator decides. |
| `changed_at` | When status, score or sign last changed, else `null`. |

If the operator ever gives a sign with neither a score nor the draw flag (not seen),
the match is still `FT` and `official`, with `null` goals.

### When does a run do work?

GitHub's cron wakes up every 15 minutes; the **code** decides what the bulletin does
(the results step runs every time and sends nothing when nothing is due):

* From 36 h before a close until 3 h after it: every 15 minutes.
* Otherwise every 2 hours.
* Once a day at 07:07 UTC (10:07 Turkey time, when the new programme opens).

The site is deployed when the content hash (without `generated_at`) changed, or
when the last deploy is more than 6 h old (heartbeat), or when `results.json` or a file of
Norway or Finland changed (or differs from the last one that was deployed); a manual run
with `force` always deploys.
Only a published change is
committed (`site/` and `data/`: the archive and the states); thanks to the heartbeat
that is at least one commit every 6 hours, which should keep GitHub from disabling
the schedule after 60 days without activity in a public repository. GitHub does not
document whether commits made with GITHUB_TOKEN count as activity, so the workflow
also calls the "enable workflow" API every Monday morning (the usual keepalive approach).

The gate timestamps (last run, last odds time, result retries) change on almost
every run. They are kept in the GitHub Actions cache, not in git, so the 2 h gate
works without a commit per run. If the cache is gone, the copy in git is used and
the next run does one full fetch. A run that changes nothing makes no commit and no
deploy. If the schedule is ever disabled anyway (for example after a long break),
enable it again in the Actions tab.

### Optional: precise trigger (Cloudflare Worker)

GitHub cron is best effort (one measurement: median 26 min late, worst 10 h).
If that hurts: create a free Cloudflare account, install `wrangler`, check the
two values in `cloudflare/wrangler.toml`, create a fine-grained GitHub token
limited to this one repo with only the repository permission **Actions: Read and
write** (`workflow_dispatch` needs it; it cannot change files in the repo), run
`npx wrangler secret put GITHUB_TOKEN`, then `cd cloudflare && npx wrangler deploy`.
The Cloudflare dashboard works too: create a Worker from `worker.js`, add
`GITHUB_REPO` and `BULTEN_URL` (text) and `GITHUB_TOKEN` (secret) under
**Settings → Variables and Secrets**, and the schedule `*/5 * * * *` under
**Settings → Triggers** (the dashboard may label it “Trigger Events”). Every 5 minutes the Worker reads the published
`bulten.json` and `results.json` and, if a tick is due, starts `bulten.yml`
with `workflow_dispatch` and `force=false`, so `run.py`'s gate still decides for the
bulletin. Inside a live window of `results.json` every 5-minute tick is due;
otherwise the old rules apply (15 minutes / 2 hours / daily 07:00 UTC).
`results.json` is read from the folder of `BULTEN_URL` (optional `RESULTS_URL`
overrides); if it cannot be read, no live ticks are sent. A
missing or rejected token shows as a failed run in the Cloudflare dashboard.
GitHub's own schedule stays on as a fallback. This step is **optional**.

**Updating a Worker that is already set up** (dashboard): open the Worker, edit the
code, paste the new `worker.js`, **Deploy**, then **Settings → Triggers** and set the
cron to `*/5 * * * *`. No new variable is needed. (With wrangler:
`cd cloudflare && npx wrangler deploy`.) Without the update the old Worker ticks every
15 minutes until 3 h after a close and then every 2 hours, so during most matches
`results.json` is refreshed about every 2 hours (plus GitHub's own schedule). With the
new code but a cron left at `*/15`, live matches get a tick every 15 minutes.

The data repo runs its own copy of the code: copy `run_results.py`, `totoplan_data/`,
`cloudflare/`, `tests/`, `README.md`, `SOURCES.md` and the workflow
(`.github/workflows/bulten.yml`) there too.

**Careful:** the parts for Norway and Finland (`run_nordic.py`, `nordic/`, `nordic_data/`,
their tests, the "Nordic" steps of the workflow, the Norwegian part of `worker.js` and
the sections in these documents) were added in the data repo first. If the folder
`data-pipeline/` of the app repo does not have them, do not copy it over this one: the
"Nordic" steps and the Norwegian part of `worker.js` would be gone, and the Norwegian
files would not be refreshed any more.

### Norway and Finland

The same repo also builds the files of the Norwegian and the Finnish app:
`no/v1/coupons.json`, `no/v1/results.json` and the same under `fi/v1/`
(`run_nordic.py`, `nordic_data/`). It runs in the workflow after the Turkish steps,
with its own state (`data/nordic/`) and cache key, and cannot stop the Turkish
publication. It gives up on a source that does not answer after half a minute.

**`nordic/config.json` says which country is on.** For a country that is off no request is
sent, and its files only say `"data": "off"`.

* **Norway** (on since 28 December 2026): the data is read from a public but undocumented
  address that the operator's own site uses. There is **no** agreement with the operator
  about it (`SOURCES.md`, section 6). If the operator objects, switch Norway off at once.
* **Finland**: the operator's page is not read automatically without a written permission
  (`SOURCES.md`, section 7). Until then you can type the rounds yourself; the steps are below,
  "Adding a Finnish round by hand".

**Switching a country off** (in the browser, no programming; the example is Norway):

1. Sign in to github.com, open this repo, click the folder `nordic` and the file
   `config.json`.
2. Click the pencil at the top right (**Edit this file**).
3. In the line that starts with `"no"`, change `"on"` to `"off"`. Keep the quotes and touch
   nothing else. The line then reads
   `"no": {"data": "off", "source": "norsk_tipping"},`
4. Click **Commit changes...**. In the window, **Commit directly to the main branch** must be
   chosen; save with **Commit changes**.
5. To apply it at once: **Actions → bulten → Run workflow**, then the green **Run workflow**
   button. Without this it applies with the next run (on a quiet day that may take some
   hours).
6. After about 10 minutes open
   `https://acanonur.github.io/totoplan-veri/no/v1/coupons.json`. It must say `off` next to
   the word `data`. The apps see that there is no data when they next read the file.

To switch it on, write `"on"` in the same place. The line of Finland starts with `"fi"`; while
it says `"source": "manual"`, only rounds typed by hand are published. If the file gets broken
(a quote or a comma is missing), **both countries count as off**; the log of the step
**Build the Nordic files** says why, and the data comes back when the file is repaired. Switching
off stops new requests and the publication; old copies stay in `data/nordic/state.json` and in
the history of the repo.

An updated Cloudflare Worker (steps above) also looks at the Norwegian files: a tick every
hour, every 15 minutes in the 3 hours before a coupon closes, every 5 minutes during
matches. Without the update everything works as before, but Norway is refreshed only in the
runs that the Turkish rules start: about every 2 hours on a quiet day, so live results come
late. See `nordic/README.md` and `SOURCES.md`, sections 6 and 7.

### Adding a Finnish round by hand

Adding a round takes a few minutes. Everybody who uses the app gets it without doing anything;
while no round is open the app works as it does today (the user types or pastes the matches).

1. **Only the first time:** switch on the line of Finland in `nordic/config.json` (steps above).
   It then reads `"fi": {"data": "on", "source": "manual"}`
2. On github.com open `nordic` → `manual` → `fi.txt` in this repo and click the pencil at the
   top right (**Edit this file**).
3. Write the round **at the end of the file**. Leave the old rounds alone, their results need
   them. The matches in the order of the coupon, one per line, with a space on both sides of the
   dash:

   ```
   round: 1
   name: Lauantaivakio 1
   closes: 2.1.2027 15:58
   matches: 13
   Arsenal - Brentford
   Chelsea - Everton
   (all 13 matches)
   ```

   * `round` is a new number for every round (1, 2, 3 ...). Do not change it later and do not
     give it to another round: the apps know the round by it.
   * `closes` is the closing time in **Finnish time**: day.month.year hour:minute.
   * `matches` is the number of matches on the coupon (10 to 14). It shows when a line was
     forgotten or is too much.
   * A row counts as 0.25 euros with 13 matches and 0.10 otherwise. If it is different, add a
     line such as `price: 0,20`.
   * You can copy the list of matches from the page. Numbers in front and lines with only figures
     are skipped; delete other words such as leagues, times and channels. When each team stands on
     its own line, the numbers of the matches must be there too.
   * **Do not type play percentages or the turnover** (they are the operator's data).
4. **Commit changes...** → **Commit directly to the main branch** → **Commit changes**.
5. **Actions → bulten → Run workflow** → the green **Run workflow**. After a minute or two click
   the run at the top of the list. The box **Norway and Finland** at the bottom of its page says
   what was read: how many matches, the day and time of the close, every match. Compare it with the
   coupon. When there is no box at all, Finland is off (step 1).
6. A line in the box that starts with `WARNING: fi:` means that something is wrong. It says what
   and where, for example `fi.txt line 47` (the numbers of the lines stand on the left of the file).
   Correct it and repeat steps 4 and 5. A new round with a mistake is not published; rounds that
   were published before stay as they are.
7. The apps show the round within about an hour. When Finland was only just switched on, the
   first round can take up to 6 hours.
8. When the matches are over, add the correct row under the same round:
   `row: 1X2 1X2 1X2 1X21` (`?` for a match that is not known yet), then repeat steps 4 and 5.
   The played coupons in the app count their hits from it. The line is accepted from 100 minutes
   after the close.

In a published round you can still correct the closing time or the name of a team; the number
stays the same. When most of the matches are wrong, give the round a new number.

Delete the lines of a round 35 days after its close. If you delete them earlier, the round is not
published any more, its played coupons get no results, and the box shows a warning. If you stop
typing rounds, set the line of Finland to `"off"` again. With a written permission of Veikkaus the
rounds can be read automatically: `SOURCES.md`, section 7.

### Run and test locally

```
python3 -m unittest -v
python3 -I run.py --force --state /tmp/s.json --out /tmp/site --archive /tmp/a
python3 -I run_results.py --state /tmp/s.json --out /tmp/site
```

`run_results.py` also takes `--now <ISO UTC>` and `--max-requests-per-host N`. Its
exit codes: 0 ok (changed or not, also when a source failed: a warning, old values
kept), 2 invalid document.

Exit codes of `run.py`: 0 ok (changed or not), 1 the operator API failed and
there is no previous file, 2 the built document was invalid (the old one stays).

### Risks

* The sources are unofficial endpoints and may change. Fix them here; no app
  update is needed. One failing source is a warning. If the operator API fails,
  the old file stays; with no old file the run fails.
* Respect the sites' terms. Requests are low-rate: for the bulletin at most about 100
  a day for each dealer host and about 200 for Bilyoner and the operator; on match days the results step adds roughly one to two hundred
  each to the live-score endpoint and the operator. The iddaa.com membership contract
  forbids automated programs (see `SOURCES.md`, section 5).
* No dealer or bookmaker name appears in the app, in `bulten.json` or in
  `results.json`.
* Play percentages are a volume-weighted mean of the sources that answered (fixed
  weights, an approximate estimate because no source publishes play counts; see
  `SOURCES.md`), not a pool-wide figure.

### Data model notes

* `prob_src` is `odds` (derived from licensed fixed odds with the power method).
  Without odds, `prob`, `prob_src` and `value` are null: the play percentages are
  never published as a probability (until 20 Dec 2026 a `crowd` fallback did that,
  and the app showed it as if it came from odds).
* `play_pct_sources` is only a count.
* `percentages_at` is the last time the percentages **changed**, so an unchanged
  file does not count as a new publication.
* `carryover_try` is null when the earlier results are not available.
* `estimated_turnover_try` is the median pool of the last 8 usable rounds divided
  by 0.775 (`Game.SPOR_TOTO.payoutRatio` in the app), rounded to 100 000.
* State: `data/state.json` (last percentages, last probabilities, number
  mapping, results, `last_publish_at`, `last_odds_at`). History:
  `data/archive/<program_no>.json` (the closed bulletin and, once known, the
  results).
