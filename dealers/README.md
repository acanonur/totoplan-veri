# Bayi kupon doldurma betikleri / Dealer coupon-fill scripts

Önce Türkçe, sonra İngilizce. / Turkish first, then English.

---

## Türkçe

### Bu klasör nedir?

Toto Plan, sonuç ekranında "Bayiye aktar" düğmesine basılınca lisanslı bir e-bayinin kendi Spor Toto kupon sayfasını uygulamanın içindeki WebView'de açar. Bu klasördeki betikler o sayfadaki kutucukları sizin yerinize işaretler. Kullanıcı bayiye kendi giriş yapar, kuponu kontrol eder ve bayinin kendi Oyna düğmesine kendisi basar. Akış betiği olan her bayide aynıdır: her kupon bir dokunuşla doldurulur, oynamak kullanıcıdadır. Nesine, Misli ve iddaa.com betikleri, kullanıcının oynadığı kuponun sonucunu sayfadan da okur.

| Dosya | Görevi |
| --- | --- |
| `nesine-4.js`, `bilyoner-1.js`, `misli-5.js`, `iddaa-2.js`, `birebin-1.js` | Bayi sayfasına enjekte edilen betikler (otomatik doldurma; `nesine-4.js`, `misli-5.js` ve `iddaa-2.js` kullanıcının oynadığı kuponun sonucunu da okur). Elle düzenlemeyin, aşağıya bakın. `nesine-1.js`, `misli-1.js` (yalnızca masaüstü şablonu), `misli-2.js` ve `iddaa-1.js` önceki sürümlerdir. Kuponları toplu kaydeden sürümler (Nesine 2 ve 3, Misli 3 ve 4) kaldırıldı: yalnızca test uygulamalarının paketindeydiler, hiçbir uygulama onları uzaktan almadı. |
| `dev/core.part.js`, `dev/play.part.js`, `dev/<bayi>.part.js`, `dev/build.mjs` | Betiklerin kaynağı. `node dev/build.mjs` betikleri üretir. `play.part.js` yalnızca `build.mjs` içinde `plays: true` olan bayilere (Nesine, Misli, iddaa.com) eklenir. |
| `dev/mock/`, `dev/play-mock.mjs` | Oynama sonucunu okuma için kendi yazdığımız taklit sayfalar ve onları ağsız deneyen düzenek. |
| `manifest.template.json` | Bayi listesi. Oley `manual` (elle) olarak yazılıdır, betiği yoktur. |
| `manifest.json` | Şablondan üretilmiş, imzasız manifest (sha256 değerleri dolu). Uygulamaların paketlediği kopya budur. |
| `sign_manifest.py` | sha256 değerlerini doldurur, manifesti imzalar, doğrular. Python 3 ve `openssl` komutu yeter. |
| `dev/harness.mjs` | Playwright ile canlı sayfalarda deneme düzeneği. |
| `TESTED.md` | Hangi bayide ne zaman ne denendi. |

### Betikler ne yapar

- `window.__totoplan` nesnesini tanımlar: `version`, `dealer`, `check()`, `clear()`, `fill(coupon)`. Üçü de Promise döndürür. İki kez enjekte etmek zararsızdır.
- `check()` sayfanın beklenen yapıda olduğunu sınar: 15 satır, satır başına 3 işaret, beklenen blok (sekme) sayısı. Uymuyorsa `ok: false` ve bir `reason` döndürür, hiçbir şeye dokunmaz.
- `fill(coupon)` önce kendi sınamasını yapar, çarpanı (Misli alanı) 1'e getirir, bütün blokları boşaltır, kuponun işaretlerini tıklar, yaklaşık 300 ms bekler, sayfanın kendi kolon sayısını ve tutarını okur ve kuponla karşılaştırır. Uyuşmazsa `ok: false`, `reason: "price_mismatch"`. Kuponun kendi kolon sayısı veya tutarı bloklarla uyuşmuyorsa sayfaya dokunmadan `bad_coupon` döner.
- `clear()` bütün blokları boşaltır.
- Maske: 1 = "1", 2 = "X" (Bilyoner ve diğerlerinde "0" olarak da yazılır), 4 = "2".
- Bayiye özel tıklama biçimleri:
  - Nesine: `input#m-c-{satır0}-{blok0}-{işaret0}` üzerinde `click()`.
  - Bilyoner: önce blok sekmesi (radyo), sayfa yeniden çizilince düğmeleri yeniden bulur.
  - Misli: iki şablon, DOM'a bakarak seçilir. Telefon şablonu (telefonda her zaman bu gelir): `li.tabItem` sekmeleri (A-E Kolonu), her sekmede 15 `ul.listInner > li` satırı, seçili işaret `div.item.active`. Betik her sekmeyi sırayla seçer, etkin olmasını ve 15 satırın gelmesini bekler, durumu istenenden farklı her `div.item` öğesine tıklar. Sekmeler kendi seçimlerini korur. Çöp kutusu düğmesi yalnızca görünen sekmeyi boşaltır, bu yüzden `clear()` onu kullanmaz, her sekmedeki işaretleri tek tek kaldırır. Alttaki kolon sayısı (`.colomCount`) ve tutar (`.coupon`) bütün sekmelerin toplamıdır, okunan değer olarak bunlar kullanılır. Masaüstü tablosu (`td[data-column=9..23]` aralıkları) sunulursa yine desteklenir.
  - iddaa.com: `label[for=column{blok}-{maç}-{1|0|2}]`. Telefon şablonunda (sekmeler ve `aria-pressed` düğmeleri) de çalışır.
  - Birebin: `label[for=ch-{maç}-{a..e}-{1|x|2}]`. Yalnızca label tıklaması sayfaya ulaşır.

### Oynama sonucunu okuma (yalnızca `nesine-4.js`, `misli-5.js`, `iddaa-2.js`)

Bu üç betik `window.__totoplan.play` nesnesini de tanımlar. İki işlevi de hemen cevap verir (Promise değil). Yalnızca okur: tıklamaz, hiçbir şeyi değiştirmez, istek göndermez. `bilyoner-1.js` ve `birebin-1.js` betiklerinde `play` yoktur. Uygulamanın döngüsü: `docs/turkey/design/transfer.md` § 7.

| İşlev | Cevap |
| --- | --- |
| `watch({columns})` | Doldurmadan sonra çağrılır: bu kupon izlenir. `{ok: true}` veya `{ok: false, reason}`: `bad_coupon`, `unexpected_page` (sayfada eski bir sonuç var). |
| `state()` | `{ok: true, view: "form"\|"away"\|"wait", armed: boolean, outcome: "pressed"\|"played"\|"refused"\|"unsure"\|null, message: metin\|null}`. `view`: form doldurulabilir, yerinde başka bir adım var ya da henüz söylenemiyor. `message` yalnızca `refused` ve `unsure` için bayinin metnidir (tek satır, en çok 400 karakter); sayfanın kendi istek kitaplığının metni ("Network Error" gibi) verilmez, `null` olur. |

- İzleme yalnızca betiğin belleğindedir: yeni bir belge bunu bilmez (`armed: false`). Kullanıcı geri gidince tarayıcının önbelleğinden dönen belge de unutur.
- "Oynandı" kesindir; "bilinmiyor" yalnızca "oynandı" olabilir.
- Sayfadaki kolon sayısı izlenen kupondan farklıysa kullanıcı başka bir kupon oynuyordur: hiçbir şey not edilmez.

| Bayi | Basış (`pressed`) | `played` | `refused` | `unsure` |
| --- | --- | --- | --- | --- |
| Nesine | okunmaz | kupon alanında (`#sportoto-snapshot`) görünür bir `h1`-`h5` başlığında "kuponunuz oynanmıştır" | okunmaz | kupon alanında "henüz cevap alınamamıştır"; kupon alanında veya bir pencerede "oynanıp oynanmadığını" |
| Misli | okunmaz | sonuç penceresinin (`#mSportoto`) görünür başarı bölümünde "başarıyla oynanmıştır" veya `sportoto/purchase` isteğinin cevabında `success: true` | okunmaz | "hayır" demeyen başarısız istek (cevap yok, 408, 500 ve üstü) ya da `success` alanı olmayan 2xx cevabı |
| iddaa.com | onay adımındaki "Hemen Oyna" düğmesine kullanıcının basışı | sayfayı kaplayan pencerede "kuponun(uz) başarıyla oluşturuldu" veya "… oynanmıştır" (basış görülmediyse yanında "Spor Toto Kuponlarım" da gerekir) | "Hata" başlıklı pencerenin metni | hata metni yoksa veya istek cevapsız kaldıysa (ağ hatası, zaman aşımı, 408, 5xx) |

- iddaa.com'da giriş yapılmamışsa sayfa "Üye Girişi" penceresini açar: basış boşa gider.
- Misli'nin sayfası başarısız isteği kendi ilk cevap işleyicisinde yutar. Betik o işleyiciyi yalnızca oynama isteğini not etmek üzere sarar; cevabı ve işleyicilerin sırasını değiştirmez.

**Oynama sonucunu okuma yalnızca taklit sayfalarda denendi. Giriş yapılmış bir bayi sayfasında tarafımızdan hiçbir şey denenmedi** (`TESTED.md`).

### Betikler ne yapmaz

- Oyna, Hemen Oyna, Onayla, Devam, Öde, Para Yatır, Satın Al gibi hiçbir oyun, onay veya ödeme düğmesine basmaz. Giriş yapmaz, giriş formu doldurmaz veya göndermez.
- Kullanıcı adı, bakiye ve isim okumaz. Oynama sonucu için yalnızca bayinin sonuç veya hata yazısını, iddaa.com'da kullanıcının oyna düğmesine basışını ve Misli'de oynama isteğinin cevabını (durum kodu ve `success` alanı) okur.
- Parola alanlarını, çerezleri veya depolamayı okumaz. Tek istisna bayinin kendi kupon taslağıdır (Nesine `sessionStorage` anahtarı `SportotoCouponDraft`, Birebin artık taslağı okumaz: eski haftadan kalmış olabilir). Taslağa yazmaz.
- Ağa kendisi yalnızca program numarası için sayfanın kendi kullandığı herkese açık JSON adresine, çerezsiz tek bir GET gönderir (Nesine `st.nesine.com/v2/Program`, Bilyoner `apingw.bilyoner.com/sto/programs/active`, Misli `apivx.misli.com/api/web/v1/sportoto/active`, iddaa `sportotov2.iddaa.com/SporToto`). Birebin için ağ isteği yoktur ve program numarası hep `null` döner. Cevap gelmezse `program_no` `null` olur.
- Sayfadaki saatleri kullanmaz.

### Hata nedenleri (`reason`)

`form_not_found`, `layout_mismatch`, `price_not_found`, `mobile_template` (yalnızca `misli-1.js`), `bad_coupon`, `too_many_blocks`, `program_mismatch`, `program_unknown`, `multiplier_failed`, `clear_failed`, `block_failed`, `price_mismatch`, `no_readback`, `busy`, `exception`. `play.watch()` ayrıca: `unexpected_page`.

`fill()` sonucu: `{ok, filled_blocks, page_columns, page_price_try, reason?}`. Nesine yalnızca tutarı gösterir, bu yüzden `page_columns` her zaman `null` olur ve yalnızca tutar karşılaştırılır (çarpan 1 olduğu için tutar = kolon × 10 TL).

### Anahtar üretimi (sahibi yapar, depo dışında)

Özel anahtar bu depoya hiçbir zaman girmez. Bir kez, kendi bilgisayarınızda:

```sh
mkdir -p ~/keys && chmod 700 ~/keys
openssl ecparam -name prime256v1 -genkey -noout -out ~/keys/totoplan-manifest.pem
chmod 600 ~/keys/totoplan-manifest.pem
# Uygulamalara konacak genel anahtar (base64 SubjectPublicKeyInfo, tek satır):
python3 sign_manifest.py pubkey --key ~/keys/totoplan-manifest.pem
# Aynısı openssl ile:
openssl pkey -in ~/keys/totoplan-manifest.pem -pubout -outform DER | base64 -w0
```

Özel anahtarı yedekleyin (parola yöneticisi veya şifreli bir disk). Kaybederseniz uzaktan güncelleme biter ve uygulamaların yeni sürümü gerekir.

Çıkan **yalnızca genel** anahtar iki yere yapıştırılır ve ikisi aynı olmalıdır:

- Android: `TransferKeys.MANIFEST_PUBLIC_KEY`
- iOS: `TransferKeys.manifestPublicKey`

Sabit boş olduğu sürece uygulama uzaktan manifest çekmez, yalnızca paketlenmiş kopyayı kullanır. Örneğin iOS sabitini boş bırakıp yalnızca Android'de uzaktan güncelleme açabilirsiniz.

### İmzalama ve yayın

```sh
# 1) Betik veya şablon değiştiyse sha256 değerlerini doldur, imzala (çıktı geçici bir klasöre):
mkdir -p /tmp/out
python3 sign_manifest.py sign --key ~/keys/totoplan-manifest.pem \
    --manifest /tmp/out/manifest.json --sig /tmp/out/manifest.json.sig
# 2) Doğrula (genel anahtarla; uygulama sabitiyle de olur):
python3 sign_manifest.py verify --pub-b64 "<uygulamadaki base64>" \
    --manifest /tmp/out/manifest.json --sig /tmp/out/manifest.json.sig
# 3) manifest.json, manifest.json.sig ve *-N.js dosyalarını (eski sürümleri silmeden) veri deposunda site/v1/dealers/ klasörüne koy,
#    commit edip gönder, sonra Actions → bulten → Run workflow ile bir kez elle çalıştır
#    (elle çalıştırma her zaman yayınlar). Adres:
#    https://acanonur.github.io/totoplan-veri/v1/dealers/
```

İmza, `manifest.json` dosyasının tam baytları üzerindedir (ECDSA P-256, SHA-256, DER). Dosyayı imzadan sonra bir bayt bile değiştirmeyin, yeniden biçimlendirmeyin. `sign` komutu, özel anahtar depo klasörünün içindeyse çalışmayı reddeder. `manifest.json.sig` `.gitignore` içindedir.

Kapatma anahtarları: `transfer_enabled: false` bütün aktarımı, bayi satırındaki `enabled: false` yalnızca o bayiyi kapatır.

Doğrulanan uzaktaki manifest paketlenmiş kopyadan önceliklidir. `nesine-4.js`, `misli-5.js`, `iddaa-2.js` dosyalarını ve manifesti, bunları paketleyen uygulama sürümü kullanıcılara ulaşmadan önce yayımlayın: eski betiklerde `play` yoktur, uygulama kuponu doldurur ama sonucunu sayfadan okuyamaz.

### Bir site değişince betiği güncelleme

1. `dev/harness.mjs` ile durumu görün (aşağıya bakın). Hangi adımın düştüğünü ve `reason` değerini not edin.
2. Düzeltmeyi `dev/<bayi>.part.js` içinde yapın (ortak mantık `dev/core.part.js` içinde). `*-N.js` dosyalarını elle düzenlemeyin.
3. `dev/build.mjs` içinde o bayinin `version` değerini artırın (ör. 4 → 5). Çıktı dosyası `nesine-5.js` olur. `manifest.template.json` içindeki `script_url` değerini de `nesine-5.js` yapın. Eski dosyaları (`nesine-4.js` vb.), eski uygulamalar kullandığı için veri deposunda bırakın. iPhone uygulaması uzaktan manifestte yalnızca kendi paketindeki betiği çalıştırır; yeni sürümü tanımayan eski bir iPhone uygulaması o bayiyi listeden çıkarır.
4. `node dev/build.mjs`, ardından hem `desktop` hem `pixel` profilinde harness'i çalıştırın; Nesine, Misli veya iddaa.com için `node dev/play-mock.mjs` de çalıştırın. `TESTED.md` dosyasını güncelleyin.
5. `python3 sign_manifest.py fill` ile imzasız `manifest.json` dosyasını yenileyin, uygulamaların paketlenmiş betik ve manifest kopyalarını güncelleyin (kopyalar bu klasörle aynı olmalı, bir test bunu denetler).
6. İmzalayıp yayınlayın (yukarıda). Sürüm kuralı: sayfada zaten aynı ya da daha yeni sürüm varsa betik kendini yeniden kurmaz.

### Deneme düzeneği

```sh
cd data-pipeline/dealers/dev
npm i playwright && npx playwright install chromium     # bir kez
node harness.mjs nesine desktop      # bir bayi, masaüstü profili
node harness.mjs birebin pixel       # Pixel 7 profili
node harness.mjs misli pixel         # Misli telefon şablonu (uygulamanın varsayılan WebView'ine en yakın profil)
node harness.mjs misli wide980       # masaüstü UA ve 980 px genişlik: Misli'nin masaüstü tablosu
node harness.mjs all blank           # ağsız: form olmayan sayfada reddetme denemesi
node play-mock.mjs                   # ağsız: oynama sonucunu okuma, taklit sayfalar (bkz. dev/mock)
node play-mock.mjs misli             # yalnızca adında "misli" geçen senaryolar
```

`play-mock.mjs` taklit sayfaları bayilerin adresleriyle sunar ve başka her isteği engeller; hiçbir şey ağa çıkmaz. Taklit sayfalar, araştırmanın bayi sayfaları hakkında anladığını gösterir; gerçek sayfaların öyle davrandığını kanıtlamaz. `python3 -m unittest` (data-pipeline içinde) node ve Playwright varsa bu düzeneği de çalıştırır.

Harness yalnızca GET ile genel sayfaları yükler, saat dilimi `Europe/Istanbul`'dur. Giriş yapmaz, form göndermez, oyun düğmesine basmaz. Her sayfa yüklemesi tek yüklemedir. Çıktı (ekran görüntüleri, `result-*.json`) varsayılan olarak `dev/out/` içine gider (`.gitignore`'da), `--out` ile başka klasör verin. Sitelere makul aralıklarla yükleme yapın.

### Bilinen sınırlar

- Oynama sonucunu okuma: girişten sonrası hiçbir bayide tarafımızdan görülmedi. Betik işaretleri değil yalnızca kolon sayısını karşılaştırır: aynı kolon sayısında değiştirilip oynanan kupon da sayılır. Misli'de eski başarı yazısı aynı belgede yeniden gösterilirse sayılabilir (çok düşük olasılık). Cevap listesi (`handlers`) okunamazsa yutulan bir hata `unsure` vermez. Otomasyon bir bayinin şartlarına aykırı olabilir (`docs/LEGAL-CHECKLIST.md`).
- Misli: sayfa şablonu ekran genişliğine göre seçiyor ve sayfanın meta viewport'u `width=device-width`, bu yüzden telefon WebView'i her zaman telefon şablonunu alır (masaüstü kullanıcı ajanı ve geniş görünüm yetmez). Bu yüzden manifestte Misli için `user_agent: default` vardır, `viewport_width` yoktur. Çerez penceresi (OneTrust) telefonda satırların üstünü örter ve kullanıcının seçimine bırakılır: betik onu kabul etmez, reddetmez, kapatmaz. Pencere açıkken de kutucuklar doldurulur, kullanıcı yanıtlayınca görür. Sekmeler var ama maç listesi boşsa `check()` `form_not_found` döner (sayfa yüklenince yeniden denenir); liste eksikse (1 ile 14 satır) `layout_mismatch` döner. Gerçek bir Android WebView'de denenmedi.
- Oley: kenar sunucusu başsız tarayıcıları engelliyor, DOM'u hiç gözlemlenmedi. `manual` modunda, betiksiz.
- Birebin: sayfada program numarası yok, bu yüzden program denetimi yapılamaz (`program_checked: false`). Uygulama kullanıcıya uyarı göstermelidir.
- Bayiler istemci tarafında 2.500 kolon sınırını uygulamıyor görünüyor (Birebin 2.187 ve fazlasını da gösterdi). Sınır kupon planında uygulanır, bayinin sunucusu oynarken karar verir.
- iddaa.com'un üyelik sözleşmesi (madde 5.2.10) otomatik programları, robotları ve veri madenciliğini yasaklar. Diğer bayilerin okunabilen sözleşmelerinde bot ifadesi yok; bu izin anlamına gelmez. Bayilerin sözleşmeleri hesabın üçüncü kişilerce kullanılmasını da yasaklar ve gerekçesiz askıya alma hakkı tanır. Bu yüzden kullanıcı girişi, onay ve Oyna düğmesi her zaman kullanıcıdadır.

---

## English

### What is this folder?

When the user taps "Bayiye aktar" on the result screen, Toto Plan opens a licensed e-dealer's own Spor Toto coupon page in an in-app WebView. The scripts in this folder tick the boxes on that page for the user. The user logs in on the dealer page, checks the coupon and presses the dealer's own play button. The flow is the same at every dealer with a script: each coupon is filled by a tap, and playing stays with the user. The scripts for Nesine, Misli and iddaa.com also read on the page what became of the coupon that the user plays.

| File | Purpose |
| --- | --- |
| `nesine-4.js`, `bilyoner-1.js`, `misli-5.js`, `iddaa-2.js`, `birebin-1.js` | Scripts injected into the dealer page (auto-fill; `nesine-4.js`, `misli-5.js` and `iddaa-2.js` also read what became of the coupon that the user plays). Generated, do not edit by hand. `nesine-1.js`, `misli-1.js` (desktop template only), `misli-2.js` and `iddaa-1.js` are earlier versions. The versions that saved coupons in bulk (Nesine 2 and 3, Misli 3 and 4) were removed: they were only inside test builds of the app, and no app ever loaded them from the data address. |
| `dev/core.part.js`, `dev/play.part.js`, `dev/<dealer>.part.js`, `dev/build.mjs` | Script sources. `node dev/build.mjs` builds the scripts. `play.part.js` goes only into dealers with `plays: true` in `build.mjs` (Nesine, Misli, iddaa.com). |
| `dev/mock/`, `dev/play-mock.mjs` | Our own mock pages for reading a play, and the offline runner for them. |
| `manifest.template.json` | The dealer list. Oley is `manual` and has no script. |
| `manifest.json` | Unsigned manifest built from the template (sha256 values filled in). This is the copy the apps bundle. |
| `sign_manifest.py` | Fills the sha256 values, signs and verifies the manifest. Python 3 and the `openssl` command are enough. |
| `dev/harness.mjs` | Playwright test harness for the live pages. |
| `TESTED.md` | What was tested on which dealer and when. |

### What the scripts do

- They define `window.__totoplan = { version, dealer, check, fill, clear }`. All three functions return Promises. Injecting twice is harmless.
- `check()` self-tests the page: 15 rows, 3 signs per row, the expected number of blocks (tabs). On a mismatch it returns `ok: false` and a `reason`, and touches nothing.
- `fill(coupon)` self-tests first, forces the multiplier to 1, empties every block, clicks the coupon's signs, waits about 300 ms, reads the page's own column count and price and compares them with the coupon. On a difference it returns `ok: false, reason: "price_mismatch"`. If the coupon's own column count or price does not match its blocks, it returns `bad_coupon` without touching the page.
- `clear()` empties every block.
- Masks: 1 = "1", 2 = "X" (written "0" on some dealers), 4 = "2".
- Click method per dealer:
  - Nesine: `click()` on `input#m-c-{row0}-{block0}-{sign0}`.
  - Bilyoner: click the block tab (radio), wait for the re-render, query the pills again.
  - Misli: two templates, chosen by looking at the DOM. Phone template (what a phone always gets): `li.tabItem` tabs (A-E Kolonu), 15 `ul.listInner > li` rows per tab, a selected sign is `div.item.active`. The script selects each tab in turn, waits until it is active and its 15 rows are there, and clicks every `div.item` whose state differs from the wanted one. Tabs keep their own selections. The trash button clears only the visible tab, so `clear()` does not use it: it removes the active signs one by one on every tab. The footer column count (`.colomCount`) and price (`.coupon`) cover all tabs and are the read-back. The desktop table (`td[data-column=9..23]` ranges) is still supported when the page serves it.
  - iddaa.com: `label[for=column{block}-{match}-{1|0|2}]`. The phone template (tabs and `aria-pressed` buttons) works too.
  - Birebin: `label[for=ch-{match}-{a..e}-{1|x|2}]`. Only label clicks reach the page state.

### Reading what became of a play (`nesine-4.js`, `misli-5.js`, `iddaa-2.js` only)

These three scripts also define `window.__totoplan.play`. Both functions answer at once (no Promise). They only read: no click, no change, no request. `bilyoner-1.js` and `birebin-1.js` have no `play`. The app's loop: `docs/turkey/design/transfer.md` § 7.

| Function | Answer |
| --- | --- |
| `watch({columns})` | Called after a fill: this coupon is watched. `{ok: true}` or `{ok: false, reason}`: `bad_coupon`, `unexpected_page` (an old result is still on the page). |
| `state()` | `{ok: true, view: "form"\|"away"\|"wait", armed: boolean, outcome: "pressed"\|"played"\|"refused"\|"unsure"\|null, message: string\|null}`. `view`: the form can be filled, another step is in its place, or neither can be said yet. `message` is the dealer's text for `refused` and `unsure` only (one line, at most 400 characters); a text of the page's own request library (such as "Network Error") is not passed on: `null`. |

- The watch is only in the script's memory: a new document knows nothing of it (`armed: false`). A document that comes back from the browser's cache when the user goes back has forgotten it too.
- "Played" is final; only "played" ends "unsure".
- When the column count on the page is not the watched coupon's, the user plays another coupon: nothing is noted.

| Dealer | Press (`pressed`) | `played` | `refused` | `unsure` |
| --- | --- | --- | --- | --- |
| Nesine | not read | "kuponunuz oynanmıştır" in a visible `h1` to `h5` in the coupon area (`#sportoto-snapshot`) | not read | "henüz cevap alınamamıştır" in the coupon area; "oynanıp oynanmadığını" in the coupon area or in a dialog |
| Misli | not read | "başarıyla oynanmıştır" in the visible success part of the result window (`#mSportoto`), or `success: true` in the answer to the `sportoto/purchase` request | not read | a failed request without an answer that says no (no response, 408, 500 and above), or a 2xx answer without a `success` field |
| iddaa.com | the user's press of "Hemen Oyna" in the confirm step | "kuponun(uz) başarıyla oluşturuldu" or "… oynanmıştır" in a window over the page (without a seen press it also needs "Spor Toto Kuponlarım" there) | the text of the window titled "Hata" | the error has no text, or the request got no answer (network error, time-out, 408, 5xx) |

- At iddaa.com, when nobody is logged in the page opens "Üye Girişi": the press comes to nothing.
- Misli's page swallows a failed request in its own first response handler. The script wraps that handler only to note the play request; the answer and the order of the handlers stay as they were.

**Reading a play was tried on mock pages only. We have tried nothing on a logged-in dealer page** (`TESTED.md`).

### What the scripts never do

- They never click a play, confirm or payment button (Oyna, Hemen Oyna, Onayla, Devam, Öde, Para Yatır, Satın Al). They never log in and never fill or submit a login form.
- They never read a user name, the balance or the user's name. For the result of a play they read only the dealer's result or error text, at iddaa.com the user's press of the play button, and at Misli the answer to the play request (its status code and `success` field).
- They never read password fields, cookies or storage. The one exception is the dealer's own coupon draft (Nesine `sessionStorage` key `SportotoCouponDraft`), read only to find the programme number. They never write to it. Birebin's draft is no longer read: it can be left over from an earlier week.
- The only request they send themselves is one GET without cookies to the public JSON the page itself uses, for the programme number (Nesine `st.nesine.com/v2/Program`, Bilyoner `apingw.bilyoner.com/sto/programs/active`, Misli `apivx.misli.com/api/web/v1/sportoto/active`, iddaa `sportotov2.iddaa.com/SporToto`). Birebin makes no request and its `program_no` is always `null`. If there is no answer, `program_no` is `null`.
- They never use the times shown on the page.

### Reasons

`form_not_found`, `layout_mismatch`, `price_not_found`, `mobile_template` (`misli-1.js` only), `bad_coupon`, `too_many_blocks`, `program_mismatch`, `program_unknown`, `multiplier_failed`, `clear_failed`, `block_failed`, `price_mismatch`, `no_readback`, `busy`, `exception`. `play.watch()` can also answer `unexpected_page`.

Programme check. `check()` and every `fill()` result carry `page_program_no` (number or `null`) and `program_checked` (true only when the page programme was read and the coupon carried one, so they were compared). **The app must show a warning when `program_checked` is false.** A coupon may set `require_program: true`; then `fill()` refuses with `program_unknown` instead of filling unchecked. Birebin has no pre-fill programme source, so `program_checked` is always false there. `fill()` also returns `verified`, the page read-backs that were compared (`price`, `columns`).

`fill()` returns `{ok, filled_blocks, page_columns, page_price_try, page_program_no, program_checked, verified, reason?}`. Nesine shows only the price, so `page_columns` is always `null` there and only the price is compared (with the multiplier at 1, price = columns x 10 TL).

### Key generation (the owner does this, outside the repo)

The private key never enters this repository. Once, on your own computer:

```sh
mkdir -p ~/keys && chmod 700 ~/keys
openssl ecparam -name prime256v1 -genkey -noout -out ~/keys/totoplan-manifest.pem
chmod 600 ~/keys/totoplan-manifest.pem
# The public key for the apps (base64 SubjectPublicKeyInfo, one line):
python3 sign_manifest.py pubkey --key ~/keys/totoplan-manifest.pem
# The same with openssl:
openssl pkey -in ~/keys/totoplan-manifest.pem -pubout -outform DER | base64 -w0
```

Back up the private key (password manager or encrypted disk). If you lose it, remote updates stop and the apps need a new release.

Paste the **public** key only, into two places. The two values must be equal:

- Android: `TransferKeys.MANIFEST_PUBLIC_KEY`
- iOS: `TransferKeys.manifestPublicKey`

While a constant is empty, that app never fetches the remote manifest and uses only the bundled copy. For example, you can leave the iOS constant empty and enable remote updates on Android only.

### Signing and publishing

```sh
# 1) Fill the sha256 values and sign (output goes to a temporary folder):
mkdir -p /tmp/out
python3 sign_manifest.py sign --key ~/keys/totoplan-manifest.pem \
    --manifest /tmp/out/manifest.json --sig /tmp/out/manifest.json.sig
# 2) Verify (with the public key; the app constant works too):
python3 sign_manifest.py verify --pub-b64 "<base64 from the app>" \
    --manifest /tmp/out/manifest.json --sig /tmp/out/manifest.json.sig
# 3) Put manifest.json, manifest.json.sig and the *-N.js files (keep the old versions) into the site/v1/dealers/ folder of the
#    data repo, commit and push, then run Actions → bulten → Run workflow once (a manual run always
#    publishes). Address:
#    https://acanonur.github.io/totoplan-veri/v1/dealers/
```

The signature covers the exact bytes of `manifest.json` (ECDSA P-256, SHA-256, DER). Do not change or reformat the file after signing. `sign` refuses to run if the private key is inside the repository. `manifest.json.sig` is in `.gitignore`.

Kill switches: `transfer_enabled: false` turns off all transfer. `enabled: false` on a dealer row turns off that dealer.

A verified remote manifest wins over the bundled copy. Publish `nesine-4.js`, `misli-5.js`, `iddaa-2.js` and the manifest before an app version that bundles them reaches users: with the older scripts the app fills the coupon but cannot read with `play` what became of it.

### Updating a script after a site change

1. Run `dev/harness.mjs` (below) to see what broke. Note the failing step and its `reason`.
2. Fix it in `dev/<dealer>.part.js` (shared logic is in `dev/core.part.js`). Do not edit the `*-N.js` files by hand.
3. Raise that dealer's `version` in `dev/build.mjs` (for example 4 to 5). The output file becomes `nesine-5.js`. Change `script_url` in `manifest.template.json` to `nesine-5.js` too. Leave the old files (`nesine-4.js` and so on) on the data host, because old app versions still use them. The iPhone app runs only a script in its own bundle, so an older iPhone app that reads a newer remote manifest drops that dealer from the list.
4. Run `node dev/build.mjs`, then the harness on both the `desktop` and `pixel` profiles, and for Nesine, Misli or iddaa.com `node dev/play-mock.mjs` too. Update `TESTED.md`.
5. Run `python3 sign_manifest.py fill` to refresh the unsigned `manifest.json`, then update the apps' bundled script and manifest copies (they must equal this folder; a test checks that).
6. Sign and publish (above). Version rule: a script does not reinstall itself when the page already has the same or a newer version.

### Test harness

```sh
cd data-pipeline/dealers/dev
npm i playwright && npx playwright install chromium     # once
node harness.mjs nesine desktop      # one dealer, desktop profile
node harness.mjs birebin pixel       # Pixel 7 profile
node harness.mjs misli pixel         # Misli phone template (closest to the app's default WebView)
node harness.mjs misli wide980       # desktop UA and 980 px wide layout: Misli's desktop table
node harness.mjs all blank           # offline: refusal on a page that is not a coupon form
node play-mock.mjs                   # offline: reading a play against the mock pages (dev/mock)
node play-mock.mjs misli             # only the scenarios whose name contains "misli"
```

`play-mock.mjs` serves the mock pages at the dealers' addresses and refuses every other request, so nothing reaches the network. The mocks show what the research understood about the dealer pages; they do not prove that the real pages behave so. `python3 -m unittest` (in `data-pipeline`) runs it too when node and Playwright are there.

The harness loads the public pages with GET only, time zone `Europe/Istanbul`. It never logs in, never submits, never presses a play button. Each run is one page load per dealer. Output (screenshots, `result-*.json`) goes to `dev/out/` by default (git-ignored); use `--out` for another folder. Be gentle with the sites: do not loop it.

### Known limits

- Reading a play: we have seen nothing after a login at any dealer. The scripts compare only the column count, not the marks: a coupon that was changed and has the same count counts too. At Misli an old success text shown again in the same document would count (very unlikely). If the list of response handlers cannot be read, a swallowed failure gives no `unsure`. Automation can be against a dealer's terms (`docs/LEGAL-CHECKLIST.md`).
- Misli: the page picks its template from the layout width, and its meta viewport is `width=device-width`, so a phone WebView always gets the phone template (a desktop user agent and a wide viewport do not help). The manifest entry therefore has `user_agent: default` and no `viewport_width`. The OneTrust cookie dialog covers rows 2 to 8 on a phone; answering it stays the user's choice, and the script neither accepts, rejects nor closes it. The boxes are filled behind it and show once the user answers. With the tabs present but an empty match list (0 rows), `check()` returns `form_not_found` (try again once the page has loaded); a partial list (1 to 14 rows) gives `layout_mismatch`. Not verified in a real Android WebView.
- Oley: its edge blocks headless browsers and its DOM was never observed. It stays `manual`, with no script.
- Birebin: the page shows no programme number, so the programme cannot be checked (`program_checked` is false). The app must warn the user.
- The dealers do not seem to enforce the 2,500-column cap on the client (Birebin even showed 2,187 and more). The cap is applied in the coupon plan; the dealer's server decides at play time.
- iddaa.com's membership agreement (clause 5.2.10) forbids automated programs, robots and data mining. The agreements of the other dealers, as far as they could be read, have no such clause; that is not permission. The dealers' agreements also forbid use of the account by third parties and allow suspension without reason. That is why login, confirmation and the play button always stay with the user.
