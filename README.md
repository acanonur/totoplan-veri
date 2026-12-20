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
| `run.py` | Giriş noktası. |
| `totoplan_data/` | Kod: `sources/` (operatör, oyun yüzdeleri, oranlar), `teammap.py`, `build.py`, `schedule.py`, `state.py`, `validate.py`, `http.py`. |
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
8. Adres farklıysa (başka kullanıcı adı ya da depo adı), uygulamadaki tek sabiti
   değiştirin: `BULLETIN_URL` (Android `BulletinClient.kt`, iOS `BulletinClient.swift`).
   Ayrıca `http.py` içindeki `USER_AGENT` ve `cloudflare/wrangler.toml` içindeki
   adresi güncelleyin.

Maliyet: herkese açık depoda GitHub Actions ve Pages ücretsizdir. Cloudflare
Worker ücretsiz katmanda çalışır.

### Çalışma sıklığı

Cron her 15 dakikada uyanır; **kod** işin yapılıp yapılmayacağına karar verir:

* Kapanışa 36 saat kala ile kapanıştan 3 saat sonra arası: 15 dakikada bir.
* Diğer zamanlar: 2 saatte bir.
* Her gün 07:07 UTC (10:07 TSİ, yeni program açılışı): zorunlu çalıştırma.

Yayın, içerik değiştiyse yapılır (`generated_at` hariç özet karşılaştırılır) ya da
son yayından 6 saat geçtiyse (kalp atışı); `force` işaretli elle çalıştırma her zaman yayınlar. Yalnızca yayınlanan değişiklikler commit edilir
(`site/`, `data/archive/` ve `data/state.json`). Kalp atışı sayesinde en az 6 saatte bir commit olur;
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
`BULTEN_URL` (metin) ile `GITHUB_TOKEN` (gizli) ekleyin; **Settings → Trigger Events**
altında `*/15 * * * *` zamanlamasını ekleyin.

Worker her 15 dakikada yayınlanmış `bulten.json` dosyasını okur, aynı kurala göre
tetik gerekip gerekmediğine bakar ve gerekiyorsa `bulten.yml` iş akışını
`workflow_dispatch` ile `force=false` olarak başlatır; işi yine `run.py`'nin kapısı
belirler. Token eksik ya da geçersizse çalıştırma Cloudflare panelinde hata olarak
görünür. GitHub'ın kendi zamanlayıcısı yedek olarak çalışmaya devam eder. Bu adım
**zorunlu değildir**.

### Yerel çalıştırma ve test

```
python3 -m unittest -v                                   # testler (ağ yok)
python3 -I run.py --force --state /tmp/s.json --out /tmp/site --archive /tmp/a
```

### Riskler

* Kaynaklar resmi API değildir; adresler veya alanlar değişebilir. Düzeltme burada
  yapılır, **uygulama güncellemesi gerekmez**. Bir kaynak çökerse uyarı verilir,
  diğerleri sürer. Operatör API'si çökerse ve eski dosya yoksa çalıştırma
  hata verir; eski dosya varsa o kalır.
* Sitelerin kullanım şartlarına saygı gösterin. İstekler düşük sıklıktadır
  (host başına günde en çok yaklaşık 100).
* Bahisçi veya bayi adı uygulamada ve `bulten.json` içinde yoktur.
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
| `run.py` | Entry point (works with `python3 -I`). |
| `totoplan_data/` | Code: `sources/` (operator, play percentages, odds), `teammap.py`, `build.py`, `schedule.py`, `state.py`, `validate.py`, `http.py`. |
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
8. If your URL differs, change the one app constant `BULLETIN_URL` (Android
   `BulletinClient.kt`, iOS `BulletinClient.swift`), the `USER_AGENT` in `http.py`
   and the addresses in `cloudflare/wrangler.toml`.

Cost: free on a public repo (Actions and Pages). The Cloudflare Worker fits the
free tier.

### When does a run do work?

Cron wakes up every 15 minutes; the **code** decides:

* From 36 h before a close until 3 h after it: every 15 minutes.
* Otherwise every 2 hours.
* Once a day at 07:07 UTC (10:07 Turkey time, when the new programme opens).

The site is deployed when the content hash (without `generated_at`) changed, or
when the last deploy is more than 6 h old (heartbeat); a manual run with `force` always deploys.
Only a published change is
committed (`site/`, `data/archive/` and `data/state.json`); thanks to the heartbeat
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
**Settings → Variables and Secrets**, and the schedule `*/15 * * * *` under
**Settings → Trigger Events**. Every 15 minutes the Worker reads the published
`bulten.json`, applies the same rule and, if a tick is due, starts `bulten.yml`
with `workflow_dispatch` and `force=false`, so `run.py`'s gate still decides. A
missing or rejected token shows as a failed run in the Cloudflare dashboard.
GitHub's own schedule stays on as a fallback. This step is **optional**.

### Run and test locally

```
python3 -m unittest -v
python3 -I run.py --force --state /tmp/s.json --out /tmp/site --archive /tmp/a
```

Exit codes of `run.py`: 0 ok (changed or not), 1 the operator API failed and
there is no previous file, 2 the built document was invalid (the old one stays).

### Risks

* The sources are unofficial endpoints and may change. Fix them here; no app
  update is needed. One failing source is a warning. If the operator API fails,
  the old file stays; with no old file the run fails.
* Respect the sites' terms. Requests are low-rate (at most about 100 a day per
  host; up to about 96 runs a day in the hot period, each with a few calls per host).
* No dealer or bookmaker name appears in the app or in `bulten.json`.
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
