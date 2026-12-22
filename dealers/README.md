# Bayi kupon doldurma betikleri / Dealer coupon-fill scripts

Önce Türkçe, sonra İngilizce. / Turkish first, then English.

---

## Türkçe

### Bu klasör nedir?

Toto Plan, sonuç ekranında "Bayiye aktar" düğmesine basılınca lisanslı bir e-bayinin kendi Spor Toto kupon sayfasını uygulamanın içindeki WebView'de açar. Bu klasördeki betikler o sayfadaki kutucukları sizin yerinize işaretler. Kullanıcı bayiye kendi giriş yapar, kuponu kontrol eder ve bayinin kendi Oyna düğmesine kendisi basar. Nesine ve Misli'de betikler ayrıca kuponları kullanıcının kayıtlı kupon listesine kaydeder (aşağıda "Otomatik kayıt"); oynamak yine kullanıcıya kalır.

| Dosya | Görevi |
| --- | --- |
| `nesine-2.js`, `bilyoner-1.js`, `misli-3.js`, `iddaa-1.js`, `birebin-1.js` | Bayi sayfasına enjekte edilen betikler (otomatik doldurma; `nesine-2.js` ve `misli-3.js` otomatik kayıt da yapar). Elle düzenlemeyin, aşağıya bakın. `nesine-1.js`, `misli-1.js` (yalnızca masaüstü şablonu) ve `misli-2.js` eski uygulamalar kullandığı için kalır. |
| `dev/core.part.js`, `dev/autosave.part.js`, `dev/<bayi>.part.js`, `dev/build.mjs` | Betiklerin kaynağı. `node dev/build.mjs` betikleri üretir. `autosave.part.js` yalnızca `build.mjs` içinde `autosave: true` olan bayilere (Nesine, Misli) eklenir. |
| `dev/mock/`, `dev/autosave-mock.mjs` | Otomatik kayıt için kendi yazdığımız taklit sayfalar ve onları ağsız deneyen düzenek. |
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
- `check()`, `clear()` ve `fill()` otomatik kayıtla değişmedi.
- Maske: 1 = "1", 2 = "X" (Bilyoner ve diğerlerinde "0" olarak da yazılır), 4 = "2".
- Bayiye özel tıklama biçimleri:
  - Nesine: `input#m-c-{satır0}-{blok0}-{işaret0}` üzerinde `click()`.
  - Bilyoner: önce blok sekmesi (radyo), sayfa yeniden çizilince düğmeleri yeniden bulur.
  - Misli: iki şablon, DOM'a bakarak seçilir. Telefon şablonu (telefonda her zaman bu gelir): `li.tabItem` sekmeleri (A-E Kolonu), her sekmede 15 `ul.listInner > li` satırı, seçili işaret `div.item.active`. Betik her sekmeyi sırayla seçer, etkin olmasını ve 15 satırın gelmesini bekler, durumu istenenden farklı her `div.item` öğesine tıklar. Sekmeler kendi seçimlerini korur. Çöp kutusu düğmesi yalnızca görünen sekmeyi boşaltır, bu yüzden `clear()` onu kullanmaz, her sekmedeki işaretleri tek tek kaldırır. Alttaki kolon sayısı (`.colomCount`) ve tutar (`.coupon`) bütün sekmelerin toplamıdır, okunan değer olarak bunlar kullanılır. Masaüstü tablosu (`td[data-column=9..23]` aralıkları) sunulursa yine desteklenir.
  - iddaa.com: `label[for=column{blok}-{maç}-{1|0|2}]`. Telefon şablonunda (sekmeler ve `aria-pressed` düğmeleri) de çalışır.
  - Birebin: `label[for=ch-{maç}-{a..e}-{1|x|2}]`. Yalnızca label tıklaması sayfaya ulaşır.

### Otomatik kayıt (yalnızca `nesine-2.js` ve `misli-3.js`)

Manifestte bayiye isteğe bağlı bir alan eklenir: `"autosave": { "saved_url": "https://..." }`. Yalnızca `fill` bayilerinde geçerlidir ve adres `allowed_hosts` içindeki bir https adresi olmalıdır (`sign_manifest.py` başkasını reddeder). `saved_url` bayinin kayıtlı kupon sayfasıdır:

- Nesine: `https://www.nesine.com/kuponlarim/sportoto-kayitli`
- Misli: `https://www.misli.com/spor-toto/kuponlarim?type=spor-toto&status=SAVE`

Bu alanı olan bayide, sayfa kullanıcının giriş yaptığını söyleyince uygulama her kuponu sırayla doldurur, "Toto Plan Kupon N" diye adlandırır ve bayinin kendi Kaydet düğmesine bir kez basar. Betiğin ek işlevleri `window.__totoplan.autosave` altındadır: `state()`, `openLogin()`, `prepare()`, `confirm()`, `next()`, `abort()`, `diag()`. Ayrıntı: `docs/turkey/design/transfer.md` § 7.

- Nesine: işlem çubuğundaki Kaydet, önizlemede `#couponName` (en çok 20 karakter), ikinci Kaydet, başarı ekranı. Sonraki kupon için uygulama sayfayı yeniden yükler.
- Misli: kayıt yalnızca önizlemede (disk simgesi) vardır. Betik önizlemeye oyun düğmesiyle değil, sayfanın kendi Vue bileşeniyle girer; bileşen beklendiği gibi değilse durur. Sunucunun kayıt cevabını sayfanın `$axios` nesnesine eklediği bir dinleyiciyle okur, cevabı değiştirmez.
- Betik giriş durumunu yalnızca var / yok / bilinmiyor olarak okur ve yalnızca kullanıcı dokununca bayinin giriş ekranını açar.

#### İşlevlerin cevapları

Hepsi Promise döndürür ve reddetmez. `state`, `diag` ve `abort` dışında aynı anda yalnızca biri çalışır; ikincisi `busy` alır. `message` boşsa cevapta yoktur. Bir pencereden alıntılanan metin düğme ve bağlantı yazılarını içermez (geriye bir şey kalmazsa bütün metin alınır), en çok 200 karakterdir. `certain` yalnızca `confirm` cevabında vardır: `true`, kuponun kaydedildiğinin (`ok`) veya kaydedilmediğinin kesin olduğu demektir; `false`, bilinmiyor.

| İşlev | Cevap |
| --- | --- |
| `state()` | `{ok: true, login: "in"\|"out"\|"unknown", view: "form"\|"preview"\|"saved"\|"dialog"\|"other", checked: sayı\|null}`. `dialog` yalnızca Misli'de. |
| `openLogin()` | `{ok: true}` veya `{ok: false, reason}`: `busy`, `user_stop`, `exception`; Misli'de ayrıca `page_changed_layout`, `unsafe_button`. |
| `prepare({name, columns, price_try, program_no, block_count})` | `{ok: true, step: "name"}` veya `{ok: false, step: "open"\|"name", reason, message?}`. Nedenler aşağıda. |
| `confirm({name})` | `{ok: true, step: "confirm", certain: true}` veya `{ok: false, step: "confirm", reason, certain, message?}`. Nedenler aşağıda. |
| `next()` | Nesine: `{ok: true, reload: true}`. Misli: `{ok: true, reload: false}` veya `{ok: false, reload: false, reason: "reset_failed"\|"user_stop"}`. `busy` ve `exception` da olabilir (`ok: false`). |
| `abort()` | `{ok: true}`; Nesine'de sayfa hâlâ tutarı hesaplıyorsa `{ok: true, reload: true}`: önizleme sonradan kendiliğinden açılacağı için uygulama sayfayı yeniden yükler |
| `diag()` | `{ok: true, text}`; metindeki her rakam `#` olur |

`prepare` nedenleri:

- İkisinde, `step: "open"`: `busy`, `user_stop`, `bad_coupon`, `exception`, `logged_out` (yalnızca sayfa "giriş yok" derse; bilinmiyorsa devam eder). `step: "name"`: `name_failed`, `name_too_long`.
- Nesine, `open`: `form_not_found`, `save_not_found`, `unsafe_button`, `dealer_message`, `timeout`, `unsafe_page`, `price_mismatch`.
- Misli, `open`: `dialog` (bayinin bir penceresi açık, hiçbir şeye dokunulmadı), `form_not_found`, `page_changed_layout`, `price_mismatch`, `program_unknown`, `program_mismatch`, `save_not_found`, `unsafe_button`, `timeout`, `dealer_message`, `unexpected_page`.

`confirm`, düğmeye basılmadan önce (hepsi `certain: true`): `name_failed`, `logged_out`, `save_not_found`, `unsafe_button`; Nesine'de `unsafe_page`; Misli'de `unexpected_page` ve açık hata penceresi için `dealer_message`. `user_stop` ve `exception` basmadan önce kesin, bastıktan sonra kesin değildir. `busy` `certain: false` döner.

`confirm`, basıldıktan sonra (her iki bayide en çok 30 sn beklenir):

| Bayi | Görülen | Cevap |
| --- | --- | --- |
| Nesine | başarı ekranı | `ok` |
| Nesine | "Kuponunuz oynanmıştır" | `unexpected_page`, `certain: false` |
| Nesine | Kaydet pasifleşip yeniden etkin oldu (+1 sn), o anla birlikte yeni bir pencere geldi, aynı adlı önizleme duruyor, basıştan beri hiçbir pencere yalnızca hata veya "kaydedildi" demiyor | `dealer_message`, `certain: true` |
| Nesine | alıntılanacak başka her pencere | `dealer_message`, `certain: false` |
| Nesine | pencere yok | `timeout`, `certain: false` |
| Misli | sunucu `success: true` veya başarı yazısı | `ok` |
| Misli | sunucu `success: false` | `dealer_message`, `certain: true`, sunucunun metni |
| Misli | reddedilen istek dinleyiciye ulaştı | `network`, `certain: false` |
| Misli | hata penceresi veya giriş kaybı, cevap yok (ilk işaretten 10 sn sonra) | `dealer_message` veya `logged_out`, `certain: false` |
| Misli | hiçbir şey | `timeout`, `certain: false` |

**Kaydetme yalnızca taklit sayfalarda denendi. Giriş yapılmış bir bayi sayfasında hiç denenmedi** (`TESTED.md`).

### Betikler ne yapmaz

- Oyna, Hemen Oyna, Onayla, Devam, Öde, Para Yatır, Satın Al gibi hiçbir oyun, onay veya ödeme düğmesine basmaz. Giriş yapmaz, giriş formu doldurmaz veya göndermez.
- Kullanıcı adı, bakiye ve isim okumaz. `diag()` metni (destek için, rakamlar `#` olur) açık pencerelerin metnini içerir; kullanıcı kopyalamazsa hiçbir yere gitmez.
- Parola alanlarını, çerezleri veya depolamayı okumaz. Tek istisna bayinin kendi kupon taslağıdır (Nesine `sessionStorage` anahtarı `SportotoCouponDraft`, Birebin artık taslağı okumaz: eski haftadan kalmış olabilir). Taslağa yazmaz.
- Ağa kendisi yalnızca program numarası için (kaydı sayfanın kendi düğmesi gönderir), sayfanın kendi kullandığı herkese açık JSON adresine, çerezsiz tek bir GET gönderir (Nesine `st.nesine.com/v2/Program`, Bilyoner `apingw.bilyoner.com/sto/programs/active`, Misli `apivx.misli.com/api/web/v1/sportoto/active`, iddaa `sportotov2.iddaa.com/SporToto`). Birebin için ağ isteği yoktur ve program numarası hep `null` döner. Cevap gelmezse `program_no` `null` olur.
- Sayfadaki saatleri kullanmaz.

### Hata nedenleri (`reason`)

`form_not_found`, `layout_mismatch`, `price_not_found`, `mobile_template` (yalnızca `misli-1.js`), `bad_coupon`, `too_many_blocks`, `program_mismatch`, `program_unknown`, `multiplier_failed`, `clear_failed`, `block_failed`, `price_mismatch`, `no_readback`, `busy`, `exception`. Otomatik kayıtta ayrıca: `user_stop`, `timeout`, `logged_out`, `save_not_found`, `name_failed`, `name_too_long`, `unsafe_button`, `unsafe_page`, `unexpected_page`, `page_changed_layout`, `dealer_message`, `network`, `reset_failed`, `dialog`.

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

### Bir site değişince betiği güncelleme

1. `dev/harness.mjs` ile durumu görün (aşağıya bakın). Hangi adımın düştüğünü ve `reason` değerini not edin.
2. Düzeltmeyi `dev/<bayi>.part.js` içinde yapın (ortak mantık `dev/core.part.js` içinde). `*-N.js` dosyalarını elle düzenlemeyin.
3. `dev/build.mjs` içinde o bayinin `version` değerini artırın (ör. 2 → 3). Çıktı dosyası `nesine-3.js` olur. `manifest.template.json` içindeki `script_url` değerini de `nesine-3.js` yapın. Eski dosyaları (`nesine-2.js` vb.), eski uygulamalar kullandığı için veri deposunda bırakın. iPhone uygulaması uzaktan manifestte yalnızca kendi paketindeki betiği çalıştırır; yeni sürümü tanımayan eski bir iPhone uygulaması o bayiyi listeden çıkarır.
4. `node dev/build.mjs`, ardından hem `desktop` hem `pixel` profilinde harness'i çalıştırın; Nesine veya Misli için `node dev/autosave-mock.mjs` de çalıştırın. `TESTED.md` dosyasını güncelleyin.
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
node autosave-mock.mjs               # ağsız: otomatik kayıt, taklit sayfalar (bkz. dev/mock)
node autosave-mock.mjs misli         # yalnızca adında "misli" geçen senaryolar
```

`autosave-mock.mjs` taklit sayfaları bayilerin adresleriyle sunar ve başka her isteği engeller; hiçbir şey ağa çıkmaz. Taklit sayfalar, araştırmanın bayi sayfaları hakkında anladığını gösterir; gerçek sayfaların öyle davrandığını kanıtlamaz. `python3 -m unittest` (data-pipeline içinde) node ve Playwright varsa bu düzeneği de çalıştırır.

Harness yalnızca GET ile genel sayfaları yükler, saat dilimi `Europe/Istanbul`'dur. Giriş yapmaz, form göndermez, oyun düğmesine basmaz. Her sayfa yüklemesi tek yüklemedir. Çıktı (ekran görüntüleri, `result-*.json`) varsayılan olarak `dev/out/` içine gider (`.gitignore`'da), `--out` ile başka klasör verin. Sitelere makul aralıklarla yükleme yapın.

### Bilinen sınırlar

- Otomatik kayıt: girişten sonrası hiçbir bayide görülmedi. Misli'nin kayıtlı kupon listesinde çoklu seçim yok (sayfa kodundan okundu): kullanıcı kuponları tek tek açıp onaylar. Bayi aynı adlı kuponu reddedebilir (bilinmiyor). Otomatik işlem bayinin şartlarına aykırı olabilir (`docs/LEGAL-CHECKLIST.md`). Diğer riskler: `docs/turkey/design/transfer.md` § 7.7.
- Misli: sayfa şablonu ekran genişliğine göre seçiyor ve sayfanın meta viewport'u `width=device-width`, bu yüzden telefon WebView'i her zaman telefon şablonunu alır (masaüstü kullanıcı ajanı ve geniş görünüm yetmez). Bu yüzden manifestte Misli için `user_agent: default` vardır, `viewport_width` yoktur. Çerez penceresi (OneTrust) telefonda satırların üstünü örter ve kullanıcının seçimine bırakılır: betik onu kabul etmez, reddetmez, kapatmaz. Pencere açıkken de kutucuklar doldurulur, kullanıcı yanıtlayınca görür. Sekmeler var ama maç listesi boşsa `check()` `form_not_found` döner (sayfa yüklenince yeniden denenir); liste eksikse (1 ile 14 satır) `layout_mismatch` döner. Gerçek bir Android WebView'de denenmedi.
- Oley: kenar sunucusu başsız tarayıcıları engelliyor, DOM'u hiç gözlemlenmedi. `manual` modunda, betiksiz.
- Birebin: sayfada program numarası yok, bu yüzden program denetimi yapılamaz (`program_checked: false`). Uygulama kullanıcıya uyarı göstermelidir.
- Bayiler istemci tarafında 2.500 kolon sınırını uygulamıyor görünüyor (Birebin 2.187 ve fazlasını da gösterdi). Sınır kupon planında uygulanır, bayinin sunucusu oynarken karar verir.
- iddaa.com'un üyelik sözleşmesi (madde 5.2.10) otomatik programları, robotları ve veri madenciliğini yasaklar. Diğer bayilerin okunabilen sözleşmelerinde bot ifadesi yok; bu izin anlamına gelmez. Bayilerin sözleşmeleri hesabın üçüncü kişilerce kullanılmasını da yasaklar ve gerekçesiz askıya alma hakkı tanır. Bu yüzden kullanıcı girişi, onay ve Oyna düğmesi her zaman kullanıcıdadır.

---

## English

### What is this folder?

When the user taps "Bayiye aktar" on the result screen, Toto Plan opens a licensed e-dealer's own Spor Toto coupon page in an in-app WebView. The scripts in this folder tick the boxes on that page for the user. The user logs in on the dealer page, checks the coupon and presses the dealer's own play button. At Nesine and Misli the scripts can also save the coupons into the user's saved list (see "Automatic saving" below); playing stays with the user.

| File | Purpose |
| --- | --- |
| `nesine-2.js`, `bilyoner-1.js`, `misli-3.js`, `iddaa-1.js`, `birebin-1.js` | Scripts injected into the dealer page (auto-fill; `nesine-2.js` and `misli-3.js` also save). Generated, do not edit by hand. `nesine-1.js`, `misli-1.js` (desktop template only) and `misli-2.js` stay because old apps still use them. |
| `dev/core.part.js`, `dev/autosave.part.js`, `dev/<dealer>.part.js`, `dev/build.mjs` | Script sources. `node dev/build.mjs` builds the scripts. `autosave.part.js` goes only into dealers with `autosave: true` in `build.mjs` (Nesine, Misli). |
| `dev/mock/`, `dev/autosave-mock.mjs` | Our own mock pages for the automatic saving, and the offline runner for them. |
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
- `check()`, `clear()` and `fill()` did not change with the automatic saving.
- Masks: 1 = "1", 2 = "X" (written "0" on some dealers), 4 = "2".
- Click method per dealer:
  - Nesine: `click()` on `input#m-c-{row0}-{block0}-{sign0}`.
  - Bilyoner: click the block tab (radio), wait for the re-render, query the pills again.
  - Misli: two templates, chosen by looking at the DOM. Phone template (what a phone always gets): `li.tabItem` tabs (A-E Kolonu), 15 `ul.listInner > li` rows per tab, a selected sign is `div.item.active`. The script selects each tab in turn, waits until it is active and its 15 rows are there, and clicks every `div.item` whose state differs from the wanted one. Tabs keep their own selections. The trash button clears only the visible tab, so `clear()` does not use it: it removes the active signs one by one on every tab. The footer column count (`.colomCount`) and price (`.coupon`) cover all tabs and are the read-back. The desktop table (`td[data-column=9..23]` ranges) is still supported when the page serves it.
  - iddaa.com: `label[for=column{block}-{match}-{1|0|2}]`. The phone template (tabs and `aria-pressed` buttons) works too.
  - Birebin: `label[for=ch-{match}-{a..e}-{1|x|2}]`. Only label clicks reach the page state.

### Automatic saving (`nesine-2.js` and `misli-3.js` only)

A dealer in the manifest may have `"autosave": { "saved_url": "https://..." }`: fill dealers only, an https address on one of `allowed_hosts` (`sign_manifest.py` rejects anything else). `saved_url` is the dealer's page of saved coupons:

- Nesine: `https://www.nesine.com/kuponlarim/sportoto-kayitli`
- Misli: `https://www.misli.com/spor-toto/kuponlarim?type=spor-toto&status=SAVE`

For such a dealer, once the page says the user is logged in, the app fills each coupon in turn, names it "Toto Plan Kupon N" and presses the dealer's own save button once. The extra functions are under `window.__totoplan.autosave`: `state()`, `openLogin()`, `prepare()`, `confirm()`, `next()`, `abort()`, `diag()`. Their answers and the app's loop: `docs/turkey/design/transfer.md` § 7.

- Nesine: the action bar's Kaydet, a preview with `#couponName` (at most 20 characters), a second Kaydet, a success view. The app reloads the page for the next coupon.
- Misli: saving exists only in the preview (disk icon). The script enters the preview through the page's own Vue component, not through the play button, and stops if the component is not as expected. It reads the server's answer to the save through a listener on the page's `$axios` and passes the answer on unchanged.
- Of the login the script reads only yes, no or unknown, and it opens the dealer's login only on the user's tap.

#### Answers of the functions

All return Promises and never reject. Only one runs at a time, except `state`, `diag` and `abort`; a second one gets `busy`. An empty `message` is left out. A text quoted from a dialog has no button or link labels (the whole text only when nothing else is left) and is at most 200 characters. `certain` is only in the answer of `confirm`: `true` means it is known that the coupon was saved (`ok`) or was not saved; `false` means it is not known.

| Function | Answer |
| --- | --- |
| `state()` | `{ok: true, login: "in"\|"out"\|"unknown", view: "form"\|"preview"\|"saved"\|"dialog"\|"other", checked: number\|null}`. `dialog` at Misli only. |
| `openLogin()` | `{ok: true}` or `{ok: false, reason}`: `busy`, `user_stop`, `exception`; at Misli also `page_changed_layout`, `unsafe_button`. |
| `prepare({name, columns, price_try, program_no, block_count})` | `{ok: true, step: "name"}` or `{ok: false, step: "open"\|"name", reason, message?}`. Reasons below. |
| `confirm({name})` | `{ok: true, step: "confirm", certain: true}` or `{ok: false, step: "confirm", reason, certain, message?}`. Reasons below. |
| `next()` | Nesine: `{ok: true, reload: true}`. Misli: `{ok: true, reload: false}` or `{ok: false, reload: false, reason: "reset_failed"\|"user_stop"}`. Also `busy` and `exception` (`ok: false`). |
| `abort()` | `{ok: true}`; at Nesine `{ok: true, reload: true}` while the page still calculates the price: the preview would open by itself afterwards, so the app loads the page again |
| `diag()` | `{ok: true, text}`; every digit in the text is `#` |

Reasons of `prepare`:

- Both, `step: "open"`: `busy`, `user_stop`, `bad_coupon`, `exception`, `logged_out` (only when the page says logged out; an unknown login goes on). `step: "name"`: `name_failed`, `name_too_long`.
- Nesine, `open`: `form_not_found`, `save_not_found`, `unsafe_button`, `dealer_message`, `timeout`, `unsafe_page`, `price_mismatch`.
- Misli, `open`: `dialog` (a window of the dealer is open, nothing was touched), `form_not_found`, `page_changed_layout`, `price_mismatch`, `program_unknown`, `program_mismatch`, `save_not_found`, `unsafe_button`, `timeout`, `dealer_message`, `unexpected_page`.

`confirm` before the press (all `certain: true`): `name_failed`, `logged_out`, `save_not_found`, `unsafe_button`; at Nesine `unsafe_page`; at Misli `unexpected_page`, and `dealer_message` for an error popup already open. `user_stop` and `exception` are certain before the press and not after it. `busy` comes with `certain: false`.

`confirm` after the press (at most 30 s at both dealers):

| Dealer | Seen | Answer |
| --- | --- | --- |
| Nesine | the success view | `ok` |
| Nesine | "Kuponunuz oynanmıştır" | `unexpected_page`, `certain: false` |
| Nesine | Kaydet was disabled and is enabled again (+1 s), a new dialog came with that moment, the preview with this name is still there, and no dialog since the press only speaks of an error or of a saved coupon | `dealer_message`, `certain: true` |
| Nesine | any other dialog there is to quote | `dealer_message`, `certain: false` |
| Nesine | no dialog | `timeout`, `certain: false` |
| Misli | the server's `success: true`, or the success text | `ok` |
| Misli | the server's `success: false` | `dealer_message`, `certain: true`, the server's text |
| Misli | a rejected request reaches the listener | `network`, `certain: false` |
| Misli | an error popup or a lost login, no answer (10 s after the first sign) | `dealer_message` or `logged_out`, `certain: false` |
| Misli | nothing | `timeout`, `certain: false` |

**Saving was tried on mock pages only. It was never tried on a logged-in dealer page** (`TESTED.md`).

### What the scripts never do

- They never click a play, confirm or payment button (Oyna, Hemen Oyna, Onayla, Devam, Öde, Para Yatır, Satın Al). They never log in and never fill or submit a login form.
- They never read a user name, the balance or the user's name. The `diag()` text (for support, digits replaced by `#`) includes the text of open dialogs; it goes nowhere unless the user copies it.
- They never read password fields, cookies or storage. The one exception is the dealer's own coupon draft (Nesine `sessionStorage` key `SportotoCouponDraft`), read only to find the programme number. They never write to it. Birebin's draft is no longer read: it can be left over from an earlier week.
- The only request they send themselves (a save is sent by the page's own button) is one GET without cookies to the public JSON the page itself uses, for the programme number (Nesine `st.nesine.com/v2/Program`, Bilyoner `apingw.bilyoner.com/sto/programs/active`, Misli `apivx.misli.com/api/web/v1/sportoto/active`, iddaa `sportotov2.iddaa.com/SporToto`). Birebin makes no request and its `program_no` is always `null`. If there is no answer, `program_no` is `null`.
- They never use the times shown on the page.

### Reasons

`form_not_found`, `layout_mismatch`, `price_not_found`, `mobile_template` (`misli-1.js` only), `bad_coupon`, `too_many_blocks`, `program_mismatch`, `program_unknown`, `multiplier_failed`, `clear_failed`, `block_failed`, `price_mismatch`, `no_readback`, `busy`, `exception`. The automatic saving adds `user_stop`, `timeout`, `logged_out`, `save_not_found`, `name_failed`, `name_too_long`, `unsafe_button`, `unsafe_page`, `unexpected_page`, `page_changed_layout`, `dealer_message`, `network`, `reset_failed` and `dialog`.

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

### Updating a script after a site change

1. Run `dev/harness.mjs` (below) to see what broke. Note the failing step and its `reason`.
2. Fix it in `dev/<dealer>.part.js` (shared logic is in `dev/core.part.js`). Do not edit the `*-N.js` files by hand.
3. Raise that dealer's `version` in `dev/build.mjs` (for example 2 to 3). The output file becomes `nesine-3.js`. Change `script_url` in `manifest.template.json` to `nesine-3.js` too. Leave the old files (`nesine-2.js` and so on) on the data host, because old app versions still use them. The iPhone app runs only a script in its own bundle, so an older iPhone app that reads a newer remote manifest drops that dealer from the list.
4. Run `node dev/build.mjs`, then the harness on both the `desktop` and `pixel` profiles, and for Nesine or Misli `node dev/autosave-mock.mjs` too. Update `TESTED.md`.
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
node autosave-mock.mjs               # offline: automatic saving against the mock pages (dev/mock)
node autosave-mock.mjs misli         # only the scenarios whose name contains "misli"
```

`autosave-mock.mjs` serves the mock pages at the dealers' addresses and refuses every other request, so nothing reaches the network. The mocks show what the research understood about the dealer pages; they do not prove that the real pages behave so. `python3 -m unittest` (in `data-pipeline`) runs it too when node and Playwright are there.

The harness loads the public pages with GET only, time zone `Europe/Istanbul`. It never logs in, never submits, never presses a play button. Each run is one page load per dealer. Output (screenshots, `result-*.json`) goes to `dev/out/` by default (git-ignored); use `--out` for another folder. Be gentle with the sites: do not loop it.

### Known limits

- Automatic saving: nothing after a login was seen at either dealer. Misli's saved list has no multi-select (read from the page code), so the user opens and confirms the coupons one by one. A dealer may refuse a name that already exists (unknown). Automation can be against a dealer's terms (`docs/LEGAL-CHECKLIST.md`). Further risks: `docs/turkey/design/transfer.md` § 7.7.
- Misli: the page picks its template from the layout width, and its meta viewport is `width=device-width`, so a phone WebView always gets the phone template (a desktop user agent and a wide viewport do not help). The manifest entry therefore has `user_agent: default` and no `viewport_width`. The OneTrust cookie dialog covers rows 2 to 8 on a phone; answering it stays the user's choice, and the script neither accepts, rejects nor closes it. The boxes are filled behind it and show once the user answers. With the tabs present but an empty match list (0 rows), `check()` returns `form_not_found` (try again once the page has loaded); a partial list (1 to 14 rows) gives `layout_mismatch`. Not verified in a real Android WebView.
- Oley: its edge blocks headless browsers and its DOM was never observed. It stays `manual`, with no script.
- Birebin: the page shows no programme number, so the programme cannot be checked (`program_checked` is false). The app must warn the user.
- The dealers do not seem to enforce the 2,500-column cap on the client (Birebin even showed 2,187 and more). The cap is applied in the coupon plan; the dealer's server decides at play time.
- iddaa.com's membership agreement (clause 5.2.10) forbids automated programs, robots and data mining. The agreements of the other dealers, as far as they could be read, have no such clause; that is not permission. The dealers' agreements also forbid use of the account by third parties and allow suspension without reason. That is why login, confirmation and the play button always stay with the user.
