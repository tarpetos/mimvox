# Değişiklik günlüğü

## Unreleased

* **XFCE'de doğru boyut:** pencere ölçeği 2x olan bir XFCE masaüstünde, örneğin 4K ekranda, Mimvox yarı boyutta
  görünüyordu. Artık bu ayara uyuyor.
* **Amerikan yazımı:** uygulamanın, kılavuzların ve web sitesinin İngilizce metinleri artık yalnızca Amerikan
  İngilizcesi kullanıyor. Sunucuda lisans yükleyen komut artık `mimvox-server license`; eski yazım da çalışmaya devam
  ediyor.
* **Sonucun tek bir parçasını yeniden oluşturma:** bir cümle kötü çıktığında Konuşma'daki sonuçta **Parçalar**
  düğmesine basın, yanlış duyulanı işaretleyin veya metnini değiştirin ve **Yeniden oluştur** düğmesine basın.
  Yalnızca o kısım, sonucun sesi, modeli ve ayarlarıyla yeniden yapılır. Yeni denemeleri dinleyin, en iyilerini seçin
  ve **Yeni sonuç olarak kaydet** düğmesine basın; ilk sonuç olduğu gibi kalır. Henüz kaydetmediğiniz denemeler
  yeniden başlatmadan sonra da durur. Bu sürümden itibaren bilgisayarınızda yapılan sonuçlarla çalışır.
* **Normox okurken yazdıklarınızı da okur:** **Yazarken** açıkken, Normox metni hâlâ okurken yazdığınız bir sayı olduğu
  gibi kalıyordu. Artık o da okunuyor.
* **Dosyası yapılamayan konuşma kaybolmuyor:** FFmpeg olmayan bir bilgisayarda, MP3 olarak veya başka bir biçimde
  kaydedilecek bir sonuç, kayıt başarısız olunca kayboluyordu. Artık WAV olarak saklanıyor.
* **Başka bir programın sildiği Konuşma sonucu listeden hemen kalkar:** API veya MCP üzerinden silinen sonucun kartı,
  siz Konuşma'yı yeniden açana kadar kalıyordu. Artık hemen kalkıyor.
* **Programlar ve yapay zekâ asistanları için:** yeni `outputs.deleted` olayı uygulamada veya API üzerinden az önce
  silinen sonuçları bildirir, böylece listeniz güncel kalır; `voices.changed` artık bir sesin kayıtları veya referans
  klibi değiştikten sonra da gelir. `outputs.list` ve `tts.done` içindeki yeni `sha256`, bir Konuşma sonucunun
  dosyasının oluşturulduktan sonra değişip değişmediğini, `outputs.list` içindeki `takes` ise kaç parçasında, sonuçla
  birlikte silinen yeni denemeler olduğunu gösterir. `tts.generate`, `spoken` yanında `spoken_pieces` de kabul eder; bu,
  `text.normox` yanıtındaki `pieces` listesidir: sonucun parçaları metni o zaman söylendiği gibi değil, yazıldığı gibi
  gösterir.
* **“AI-generated” etiketi ve Ticari mod:** Mimvox'un yeniden başlatmadan sonra, MP3 olarak veya başka bir biçimde
  kaydedilmiş bir sonucu çalmak için yaptığı WAV'da bu etiket eksik olabiliyordu, artık her zaman var; Ticari mod da bir
  sesin kayıtlarının listesi okunamadığında, onları sizin saymak yerine sesin nereden geldiğini soruyor.

## 0.15.0

* **Mimvox bulutu:** kiralanan ekran kartları artık uzun bir metni, bir kitabı, bir seslendirmeyi veya bir sesin
  eğitimini sizin için yapabilir; bu sırada kendi bilgisayarınız boş kalır. **Nerede oluşturulsun** altında **Bulut**
  seçeneğini seçin: **Oluştur** düğmesinin yanında veya **Kuyruk** içinde bekleyen bir satırda. Bir şey göndermeden önce
  fiyatı kredi olarak ve yaklaşık süreyi en fazla üç hız için görürsünüz. Ticari modda, [web
  sitemizden](https://hevlich.com/mimvox/commercial) alınan bir lisans ve ön ödemeli kredilerle, 2.000 karakter ve üzeri
  metinler ile bir dakika ve üzeri seslendirmeler için çalışır. Her lisansa bulutu denemek için 300 ücretsiz kredi
  verilir. Mac App Store sürümünde yoktur.
* **Buluta neyin gideceğine siz karar verirsiniz:** buluta bir iş göndermediğiniz sürece her şey kendi bilgisayarınızda
  yapılır. Gönderirseniz o işin metni, dosyası veya kayıtları ve sesi Mimvox'un kiraladığı sunuculara gider. Bunlar iş
  bitince oradan silinir; sonuç ise bilgisayarınız onu aldığında veya bir gün sonra silinir. Hepsi [gizlilik
  sayfasında](https://hevlich.com/mimvox/privacy) yazılıdır. Kredileriniz iş başlayana kadar yalnızca ayrılır ve
  zamanında boş bir ekran kartı bulunmazsa geri gelir.
* **Bulutta yapılan seslendirmelerde henüz arka plan müziği yok:** müziği korumak için seslendirmeyi kendi
  bilgisayarınızda yapın. Bulutta bir seslendirme için bilgisayarınızda ses modeli veya **Çeviri** modülü gerekmez;
  Ukraynaca seslendirmede **Otomatik** dots.tts modelini seçer.
* **Buluta gönderilen işin nerede olduğunu görürsünüz:** sonucu gelene kadar **Konuşma** ve **Düzenleme** ekranlarında
  **Sonuçlar** bölümünün ilk satırıdır, kitaplarda ise **Kitaplarınız** bölümünün üstünde durur. Satır, işin durumunu,
  bloke edilen kredileri ve ne kadar ilerlediğini gösterir. Aynı metin veya dosya zaten yoldayken düğmede **Yeniden
  gönder** yazar, çünkü iki kez yapılır ve iki kez ödenir.
* **ZONOS3-Small, çok büyük ekran kartları için bir ses modeli:** üreticisine göre 70 dilin hepsini konuşur ve Ticari
  modda çalışır. Linux ve NVIDIA H100 sınıfı bir ekran kartı gerektirir; bu yüzden çoğu bilgisayar onu çalıştıramaz, ama
  bulut çalıştırır. Çalışamadığı yerde listelerde soluk görünür. **Model** listesinin sonundadır, **Çok ağır** olarak
  işaretlidir ve **Otomatik** onu bilgisayarınızda seçmez. **Model** seçimi artık yalnızca bir model kuruluyken de
  görünür.
* **Mimvox erken kapatıldığında hata penceresi çıkmıyor:** parçalarının boyutunu ölçerken kapatırsanız Windows bir
  `uv.exe` hatası gösterebiliyordu. Artık göstermiyor.
* **dots.tts daha sessiz nefes alıyor:** iki söz öbeği arasında çoğu zaman yüksek sesle nefes alıyordu. Mimvox artık bu
  nefesleri kısıyor; hafif bir nefes yine de duyulabilir.
* **dots.tts Ukraynaca ve Fincede sona kadar okuyor:** uzunca bir bölümün son sözcüklerini sık sık atlıyordu. Mimvox bu
  dillerde ona artık daha kısa bölümler veriyor.
* **Dil uyarısı Ticari modda da çalışıyor:** Yüklü ses modellerinden hiçbiri metnin dilini ticari kullanım için
  okuyamıyorsa **Konuşma**, metnin seçilenden başka bir dilde olduğunu bildirmiyordu. Artık her modda bildiriyor. Böyle
  bir dildeki kitap da tanınıyor.
* **Her cümle aynı yükseklikte:** bazı modeller bir cümleyi diğerinden çok daha kısık okuyordu ya da ses uzun bir
  cümlede giderek sönüyordu. “Konuşma” ve “Kitap” artık her modelde tüm konuşmayı aynı ses yüksekliğine getiriyor.
  Yalnızca ünlem işaretli cümle biraz daha yüksek, `[shout]` yüksek ve `[whisper]` kısık kalıyor.
* **Daha az atlanan kelime:** bir ses modeli bazen metnin sonundan çok önce duruyordu ve dublajda birkaç cümle eksik
  kalıyordu. Mimvox artık bunu fark ediyor ve o parçayı, gerekirse cümle cümle, yeniden oluşturuyor. Konuşma metnine
  göre çok kısa kalırsa bir ileti ve kuyruktaki kayıt yerleri belirtir; hem bu bilgisayarın hem de bulutun sonuçlarında.
  Kitapta da böyle bir parça yeniden oluşturulur, ama hiçbir ileti yerini belirtmez. OmniVoice denetlenmez.
* **On saniyeden kısa bir kayıttan yapılan ses hemen konuşuyor:** Mimvox böyle bir sesin hazır olduğunu söylüyor, sonra
  da henüz kaydı olmadığını bildiriyordu. Artık üç saniyelik konuşma yeterli. Daha önce böyle oluşturduğunuz bir ses,
  onu seçip **Sesleri yönet** bölümünü açtığınızda çalışır.
* **Uzun boşluk bırakmayan, aynı yükseklikte dublaj:** ses orijinalden daha hızlı konuştuğunda, birkaç cümlelik bir
  bölümden sonra bazen saniyelerce sessizlik kalıyordu. Bu süre artık cümleler arasındaki duraklamalara dağıtılıyor,
  böylece cümleler orijinale daha yakın başlıyor. Tüm bölümler de aynı yükseklikte, `[whisper]` ise kısık kalıyor.
* **ZONOS3-Mini bir metni anlaşılmaz okumadan önce uyarı:** Ses, metinden başka bir dil konuştuğunda bu olabilir;
  örneğin İngilizce bir ses ve Ukraynaca bir metin. **Konuşma** ve **Düzenleme** artık bunu bildiriyor ve metnin dilinde
  bir referans klibi ya da başka bir model öneriyor.
* **Yeni kurulum daha az yer kaplıyor:** ses klonlama modellerinden artık başlangıçta yalnızca OmniVoice işaretli;
  diğerlerini aynı yerde işaretleyebilir veya sonradan yükleyebilirsiniz. Yüklü olanlar kalır. Bu listede OmniVoice ve
  “Ukraynaca konuşma” için artık yalnızca ticari olmayan kullanıma açık oldukları yazıyor. Konuşmayı yalnızca bulut
  üretecekse **Şimdilik ses modeli yok** seçeneğini işaretleyin.
* **Chatterbox son sözcükten sonra duruyor:** bir cümleden sonra çoğu zaman üç saniyeye kadar gürültü ya da uydurma
  sözcüklerle devam ediyordu. Mimvox artık konuşmayı son sözcükten sonraki duraklamada kesiyor, böyle bir duraklama
  yoksa cümleyi yeniden oluşturuyor.
* **ZONOS3-Mini daha az boğuk:** bir cümle net, sonraki boğuk çıkabiliyordu. Cümleler artık birbirine çok daha yakın
  geliyor, en çok da sesin kaydı metnin dilindeyse. Çoğu dublajda olduğu gibi başka bir dili okuyan ses en tiz tonlarda
  hâlâ biraz değişebilir.
* **Dosyadan yapılan sese artık metin okuması söylenmiyor:** bir dosyada on saniyeden az konuşma varsa Mimvox en iyi sonuç
  için metnin tamamını okumayı öneriyordu. Artık bunu yalnızca uygulamada kaydettikleriniz için söylüyor.
* **Kurulumu açmak artık Windows'a Python yükletmiyor:** Python'un kurulum yöneticisi olan ama Python'u olmayan bir
  bilgisayarda Windows, kurulum açılır açılmaz bir Python yüklüyordu. Mimvox'un buna ihtiyacı yok: kendi Python'u var.
* **Bir seslendirme, konuştuğu dile göre yapılır:** **Düzenleme** içinde başka dilde bir döküm kaldığında, hangi ses
  modelinin konuşacağına ve Normox'un sayıları okuyup okumayacağına o dil karar veriyordu. Artık seslendirdiğiniz dil
  karar verir.
* **Ticari modda OmniVoice hakkında yanlış hata yok:** OmniVoice Ticari modda kullanılmaz ve uygulama onu orada
  başarısız veya eksik olarak gösteriyordu. Artık göstermiyor.
* **Lisans dosyasının kendi simgesi var:** `.mvxlic` dosyası artık Mimvox simgeli ve altın mühürlü bir sayfa olarak
  görünür. Çift tıklama onu eskisi gibi Mimvox'ta açar.
* **Daha kısa bir kuyruk:** her iş metninin tek satırını gösterir, metne basınca tamamı görünür. Biten işler bittikleri
  güne göre gruplanır, en yeniler önce gelir.
* **Düğmeler yerinde kalır:** **Otomatik oynatma** değiştirildiğinde genişliğini korur. **Konuşma**, **Kitap** ve
  **Düzenleme** içinde düğmeler metinlerinin yanında durur ve yalnızca küçük bir pencerede altına geçer.
* **Programlar ve yapay zekâ asistanları için:** `book.take` bitmiş bir bölüm dosyasını kitaba koyar, `book.settings`
  ise atlanacak bölümleri `skip` ile alır. `hello` kurulu olmayan ses modellerini listeler ve bu bilgisayarın onları
  çalıştırıp çalıştıramayacağını söyler. `not_ready` hatası eksik parçayı adlandırır, örneğin `whisper_missing`.

## 0.14.1

* **Yazıya dökülen metne eklediğiniz cümle altyazılarda kalıyor:** **Düzenleme** bölümünde bir satıra eklenen yeni
  cümle, kaydedilen altyazılarda ve altyazılı videoda çoğu zaman eksik kalıyordu. Artık kendi satırının yanında
  görünüyor, gerçekten söylenenler de yerinde kalıyor.
* **Başka bir programda değiştirilen sonuç şimdiki hâliyle çalıyor:** bir sonucun dosyasını düzenledikten veya
  değiştirdikten sonra, Mimvox yeniden başlatılana kadar eski ses çalıyordu. Artık yeni dosya çalıyor.
* **Programlar ve yapay zekâ asistanları için:** iki kitapta aynı adlı bir bölüm dosyası olduğunda `outputs.play`
  yanlış bölümü çalıyordu; `text.import` ise Çince veya Japonca bir kitabın tamamı için çok kısa bir okuma süresi
  veriyordu. Artık ikisi de doğru.
* **API ve MCP'den gelen yeni sesler hemen görünür:** başka bir programın oluşturduğu, yeniden adlandırdığı veya sildiği
  bir ses, ses menüsünde ancak seslerinizi açtıktan sonra değişiyordu. Menü artık hemen değişiyor.
* **Kuyruk ticari lisansınızı bekler:** lisans taşındığında, sona erdiğinde veya onaylanamadığında kuyruğun geri kalanı
  yalnızca kişisel kullanım için yapılıyordu. Artık Ticari modda eklediğiniz öğeler bekler, nedenini kendi satırında
  yazar ve Ticari mod yeniden açılınca kendiliğinden yapılır; diğer her şey devam eder. API'den ve yapay zekâ
  asistanlarından gelen işler de aynı şekilde davranır.
* **Normox yeniden yazdığınız metni de değiştirir:** **Yazarken** için **Değiştir** seçiliyken, silip bir kez daha
  yazdığınız metindeki sayılar olduğu gibi kalıyordu. Artık yeniden değiştiriliyor.
* **Ayarlar > Modüller içinde Onar:** bir şey çalışmadığında tek bir düğme konuşma motorunu ve yüklü modülleri yeniden
  kurar, yalnızca bozuk veya eksik olanları indirir. Sesleriniz, kitaplarınız, sonuçlarınız ve ayarlarınız olduğu gibi
  kalır; eski motor ancak yenisi çalışınca değiştirilir.
* **Kurulum arkasını topluyor:** güncellemeden sonra, yalnızca önceki bir Mimvox sürümünün kullanabildiği indirilmiş
  paketleri siler. Bunlar veri klasöründe birkaç GB'a kadar yer kaplıyordu.
* **Normox cümle sonundaki İngilizce birimleri doğru okur:** “The film runs 90 min. Then came 3 guests.” cümlesi “ninety
  minute” ile okunuyordu, artık “ninety minutes” olarak okunur. km, kg ve diğer birimler için de aynısı geçerlidir. Bu
  güncellemeden sonra uygulama bir kez kurulumu çalıştırmayı ister: Normox'u artık kurulum kurar.

## 0.14.0

* **Linux'ta artık yanlış "yeterli boş RAM yok" yok:** başka bir program bellek beklediğinde, bol boş bellek olsa bile
  bir model yüklenirken durduruluyordu. Mimvox artık bir modeli yalnızca Mimvox'un kendisi bellek beklediğinde durdurur.
* **VoxCPM2 yüklenirken yarı yarıya daha az RAM kullanır:** Windows'ta bir an için yaklaşık 16 GB kullanıyor ve başka
  programlar çok bellek kullandığında bellek yetersizliğinden duruyordu. Artık yaklaşık 8 GB kullanır.
* **Qwen3-TTS, bir ses modeli daha:** sesinizi on dilde (Almanca, İngilizce, İspanyolca, Fransızca, İtalyanca, Japonca,
  Korece, Portekizce, Rusça ve Çince) klonlar, Tasarım'da da kendi sözcüklerinizle anlattığınız yeni sesler oluşturur.
  dots.tts de kuruluysa bu sesler 70 dilin tamamını konuşur. Ticari modda çalışır. **Ayarlar** > **Modüller**
  bölümünden kurabilirsiniz.
* **Ayarlar'da daha az bölüm:** **Dosya denetle** artık **Ticari lisans** bölümünde, veri klasörü ise **Genel**
  bölümünde.
* **Stil yalnızca işe yarayanları gösterir:** İfade gücü ve Kalite, onları kullanmayan bir ses modelinde artık görünmez.
* **Sonuçlar Oynat'ı bekleyebilir:** **Ayarlar** > **Genel** içinde **Sonuçları oluştukça oynat** seçeneğini kapatın;
  Konuşma ve Tasarım sonuçları sessizce oluşturur ve siz Oynat'a basana kadar bekler.
* **Tasarım en fazla 30 saniye okur:** daha uzun bir metinde ses değişiyor ve modeller kendi seslerini ekliyordu.
  Tasarım artık daha kısa bir metin istiyor; uzun metinleri sakladığınız sesle Konuşma okur.
* **dots.tts ile Tasarım en fazla 12 saniye okur:** daha uzun bir metinde dots.tts sık sık sona varmadan duruyordu. Dili
  dots.tts okuduğunda Tasarım artık en fazla 12 saniyelik konuşma metni istiyor.
* **ARM64 üzerinde Linux:** ARM kartlar ve sunucular gibi 64 bit ARM bilgisayarlar için bir AppImage ve bir .deb. Mimvox
  orada işlemcide çalışır; NVIDIA kartı varsa kurulum PyTorch'un ARM için CUDA derlemesini yükler; NVIDIA GB10 üzerinde
  test edildi: konuşma, çeviri ve ses eğitimi.
* **Linux'ta RX 6700, 6600 ve 6500:** bu kartlar artık modelleri ekran kartında çalıştırır; PyTorch'un Linux derlemesi
  yalnızca RX 6800 ve 6900 çipi için kod içerir ve diğer RX 6000 kartları da bunu çalıştırır. Henüz böyle bir kartta
  denenmedi.
* **AMD grafikli bir işlemcinin yanındaki AMD kart:** ses modelleri işlemcinin içindeki grafik çipinde başlayıp hemen
  durabiliyordu. Artık yalnızca kurulumun bulduğu kartı kullanırlar.
* **Docker'da yapılan videolarda altyazılar:** Docker imajında yazı tipleri ve bir sistem kitaplığı eksikti; bu yüzden
  dublajlı video görüntüde altyazı olmadan çıkıyor, altyazılı bir videonun dışa aktarımı ise başarısız oluyordu. Artık
  ikisi de çalışıyor.
* **Ukraynaca ve Rusça metinde vurgu işaretleri ZONOS3-Mini'de:** bir vurgu işareti (vurgulu ünlüden önce + ya da akut)
  ZONOS3-Mini'ye büyük harf olarak ulaşıyordu ve model onu çoğu zaman yok sayıyordu. Artık ünlüden sonra bir akut olarak
  ulaşıyor ve ZONOS3-Mini ona daha sık uyuyor.
* **Ses aygıtı değişince oynatma devam ediyor:** bir parça duraklatılmışken ses çıkışı kaybolduğunda (bilgisayar uyku
  moduna geçtiğinde, kulaklık çıkarıldığında) oynatıcı çubuğundaki Oynat ve Boşluk tuşu hiçbir şey yapmıyordu. Oynatıcı
  artık çıkışı yeniden açıyor ve aynı yerden devam ediyor.
* **Basılı tutulan Boşluk bir kez sayılır:** Boşluk tuşunu basılı tutmak kaydı tekrar tekrar başlatıp durduruyordu, bu
  yüzden siz okurken kayıt kapalı olabiliyordu; oynatıcı da sürekli oynatma ile duraklatma arasında geçiş yapıyordu.
* **Gürültüsüz doğru kayda ait:** önceki kayıt hâlâ denetlenirken bir bölüm yeniden kaydedilirse **Gürültüsüz** yanlış
  kaydı çalabiliyordu.
* **Ticaret tek bir anahtar:** artık pencerenin üst çubuğunda ve ticari mod açıkken mavi görünüyor. Sekmeler
  pencerenin ortasında; pencere darken yalnızca simgeleri görünüyor.
* **Dil artık Ayarlar'da:** uygulamanın dilini **Ayarlar** > **Genel** bölümünden seçin. Üst çubukta ayarlar ve ses
  artık tek bir düğmede.
* **Tam ekran:** F11, Mimvox'u tüm ekranda gösterir; yeniden F11 geri döner. Mac'te Control+Command+F.
* **Konuşma oluşturulurken, kitap okunurken veya ses eğitilirken bilgisayar uyanık kalıyor:** iş artık uyku moduyla
  kesilmiyor; ekran yine de kapanabilir. Ayarlar'daki bir anahtar bunu kapatır.
* **Oluştur'un yanında otomatik oynatma:** Ayarlar'daki **Sonuçları oluştukça oynat** anahtarı artık Konuşma'da
  Oluştur'un yanında da var: **Otomatik oynatma: açık / kapalı**. Konuşma oluşturulurken açarsanız konuşma, o sırada
  çalan bittikten sonra baştan çalınır. Açıkken ses düzeyi denetimi artık ilk sözcüklerden önce görünür.
* **Konuşma hâlâ oluşturulurken ileri geri sarın:** oynatıcı çubuğunda artık metin oluşturulurken de kaydırma düğmesi
  var. Yeniden dinlemek veya ileri atlamak için hazır olan bölümün içinde tıklayın ya da sürükleyin; önceden bu yalnızca
  metnin tamamı hazır olunca çalışıyordu.
* **Konuşma'da kuyruk:** Oluştur artık metninizi, başka bir metin oluşturulurken bile kuyruğa ekler. Mimvox metinleri
  birbiri ardına oluşturur. Kuyruk, uygulama yeniden başlatıldığında da korunur ve başarısız olan bir metin diğerlerini
  durdurmaz. Yeni Kuyruk sekmesi, oluşturulan metni, bekleyenleri ve bitenleri gösterir; bitenler yeniden başlatmadan
  sonra da listede kalır. Orada kuyruğu duraklatabilir, bekleyen metinleri kaldırabilir, başarısız olan veya
  durdurulanları yeniden deneyebilirsiniz. Oynatıcı kuyruğu bir çalma listesi gibi izler ve kuyruk, çalan kendi metnini
  asla yarıda kesmez; Kuyruk sekmesinde sesi olan her metni çalabilirsiniz. Oynatıcıyı duraklattığınızda veya
  kapattığınızda, siz oynat düğmesine basana, oynatıcı kapalıyken otomatik oynatmayı açana ya da bekleyen veya
  oluşturulan başka metin yokken bir metin ekleyene veya yeniden deneyene kadar hiçbir şey kendiliğinden başlamaz.
* **Kuyruktaki bir metni değiştirin:** Kuyruk sekmesindeki her satır ses modelini gösterir; bekleyen, başarısız olan
  veya durdurulan bir metne orada başka bir model verebilirsiniz. **Sıradaki olarak oluştur** bekleyen bir metni ilk
  sıraya alır, bir metne tıklamak onu bütünüyle gösterir ve **Konuşma sekmesinde aç** onu ayarlarıyla birlikte
  Konuşma'ya geri getirir.
* **Kuyruktaki biten ve başarısız metinler için daha fazlası:** **Şununla yeniden oluştur…** biten bir metni seçtiğiniz
  modelle bir kez daha oluşturur; biten satırlarda **Dışa aktar…** ve **Klasörde göster** vardır. **Başarısızları
  yeniden dene** başarısız olan tüm metinleri tek seferde yeniden kuyruğa alır.
* **Kuyrukta ne kadar kaldığı:** Kuyruk sekmesi kaç metnin beklediğini, Mimvox modellerin bilgisayarınızdaki hızını
  öğrendiğinde de bunların yaklaşık ne kadar süreceğini gösterir.
* **Belleğe sığmayan bir model diğer metinleri durdurmaz:** metin, nedeni gösterilerek başarısız olur ve sıradaki
  başlar. Bekleyen diğer metinlerin hepsi aynı modele ihtiyaç duyuyorsa kuyruk bunun yerine duraklar ve nedenini söyler,
  böylece metinler art arda başarısız olmaz. **Sürdür** düğmesine bastığınızda, o metni kaldırdığınızda veya ona başka
  bir model verdiğinizde kuyruk devam eder.
* **Kuyrukta kitaplar:** bilgisayarınızda okunan bir kitap artık kuyrukta da yer alır. Başka bir şey oluşturulurken
  kitabın düğmesi **Kuyruğa ekle** olur ve kitap, sırası geldiğinde, eklediğiniz andaki bölümler, ses ve ayarlarla
  okunur. Kuyruk sekmesi her kitabın bölümünü ve kalan süresini gösterir; orada kitabı duraklatabilir, sürdürebilir,
  iptal edebilir veya açabilirsiniz. Duraklatılan bir kitap sıradaki öğeye yol verir.
* **Kuyrukta Düzenleme işleri ve ses eğitimi:** Düzenleme sekmesindeki her iş artık sırasını bekleyebilir: dublaj, ses
  dönüştürme, yeniden seslendirme, altyazı, yazıya dökme, parçalara ayırma ve Stüdyo'dan dışa aktarma. Başka bir şey
  oluşturulurken düğme **Kuyruğa ekle** olur ve hemen sıradaki dosyayı açabilirsiniz. Bir döküm veya çeviri gözden
  geçirilmeye hazır olduğunda, Kuyruk sekmesindeki satırı onu Düzenleme sekmesinde açar. Ses eğitimi de kuyrukta
  bekleyebilir, sesler birbiri ardına eğitilir; eğitimi satırından duraklatıp sürdürebilirsiniz. Tasarım sekmesindeki
  yeni sesler, bir kitapta kimin konuştuğunun aranması, rolleri için yeni sesler ve yeniden okunacak bölümler de artık
  kuyrukta bekler. Uygulama kapanınca kesilen bir iş kendiliğinden yeniden başlamaz: siz **Yeniden dene** düğmesine
  basana kadar kuyrukta bekler.
* **Tasarım sesleri artık boğuk duyulmuyor:** dots.tts'in okuduğu 39 dilde, tasarlanan ses telaffuzu öğrendiği anadili
  konuşanın kaydındaki boğuk, "boru içindeymiş gibi" sesi alıyordu. Bu kayıtlardan 48'i temiz kayıtlarla değiştirildi.
* **ZONOS3-Mini ile Japonca, Korece ve Çince’de tam cümleler:** yavaş konuşan bir sesle ZONOS3-Mini cümlenin ortasında
  duruyordu. Artık bu dillerin her karakterine daha fazla zaman tanıyor.
* **dots.tts ile Japonca, Korece ve Çince'de uzun metinler sonuna kadar:** yavaş konuşan bir sesle dots.tts uzun bir
  metnin sonuna gelmeden duruyordu. Artık bu dillerin her karakterine daha fazla zaman tanıyor.
* **İngilizce metinde tutarlar:** 1,250 dollars bir yıl gibi okunuyordu ("twelve fifty dollars"). Binlik virgülü olan ya
  da ardından bir para birimi veya birim gelen sayı artık tutar olarak okunuyor; yıllar yine yıl olarak okunuyor.
* **Klip oluştur ilk denemede çalışıyor ve iptal edilebiliyor:** anadili konuşan birinin cümlesini okuyan model,
  dots.tts yüklenirken ekran kartında kalıyordu, bu yüzden ilk deneme çoğu zaman belleğin yetmemesiyle bitiyordu; artık
  önce kartı boşaltıyor. **İptal** oluşturulan klibi durduruyor ve klip hazır olduğunda Konuşma, sesin kaydedilmediğini,
  oluşturulduğunu söylüyor.
* **Tasarlanan sesler diğer dillerde aksansız:** Tasarım'da oluşturulan bir ses, oluşturulduğu dilin aksanını diğer tüm
  dillere taşıyordu ve Konuşma o dilde bir klip kaydetmeyi öneriyordu; böyle bir ses için bunu kimse yapamaz. Konuşma ve
  sesin **Dil ekle** bölümü artık **Klip oluştur** sunuyor: dots.tts aynı sesle, anadili konuşan birinin telaffuzuyla o
  dilde kısa bir klip okuyor ve o dildeki konuşma bundan sonra onu kullanıyor.
* **GTX 10 serisi:** GTX 1060, 1070 ve 1080 gibi kartlar artık modelleri ekran kartında çalıştırır. Kurulum bu kartlara,
  onlar için hâlâ kod içeren en yeni PyTorch CUDA 12.6 derlemesini kurar ve böyle bir kartta kurulu Mimvox kurulumu
  yeniden çalıştırmayı ister. Linux'ta GTX 1080 ile test edildi: konuşma, çeviri ve ses eğitimi.
* **Stüdyo, Düzenleme'de yeni bir mod:** bir kaydı parçalara böler: her konuşan için bir, müzik için bir ve diğer sesler
  için bir parça. Bir parçayı sessize alabilir veya silebilir, bir bölümünü kesebilir, geri alabilir, üzerine kendi
  sesinizi koyup zaman çizelgesinde taşıyabilirsiniz. Bir parçaya veya bir bölümüne aynı sözler ve zamanlamayla başka
  bir ses verebilir, yalnızca bir parçayı veya bir bölümü çalabilir ve geri aldığınızı yineleyebilirsiniz. Yeni ses,
  seslerinizden biri olabilir veya bir ses ya da video dosyasından gelebilir. Tüm parçaların bir bölümünü birden çalmak
  veya silmek için zaman ölçeğinin üzerinde sürükleyin. Eklenen sesler ve değiştirilen sesler kendi parçasının altında
  listelenir; orada değiştirebilir veya silebilirsiniz. Miks istenen yerden çalınır ve ses olarak ya da videolarda özgün
  görüntüyle dışa aktarılır. Şarkı söyleme müzikte kalır. **Konuşma, müzik ve efektler**'i **Ayarlar** > **Modüller**
  bölümünden yükleyin.
* **Düzenlemede projeler:** açtığınız her dosya, üzerindeki çalışmanızla birlikte yeni **Projeler** listesinde kalır:
  metin, fotoğraflar, parçalar ve mod. Başka bir dosya açın, istediğinizde geri dönün.
* **Daha çok yer:** imleci pencerenin sağ kenarına götürün: oradaki düğme yan paneli gizler veya geri getirir.
  Düzenlemenin üst kısmı daha az yer kaplar.
* **Düzenleme'de yapılan dosyaların adı değişti:** yeni bir sonuç `redub_<tarih>_<saat>` yerine `edit_<tarih>_<saat>`
  adıyla kaydedilir. Önceki sonuçlar adlarını korur ve sonuç listesinde kalır.
* **Normox sayıları yazıyla yazar:** Konuşma sekmesinde sayılar, tarihler, birimler ve kısaltmalar için bir **Normox**
  paneli var. **Değiştir** bunları cümleye uygun biçimde yazıyla yazar. **Vurgula** metni olduğu gibi bırakır, konuşmada
  sözcükler söylenir. Tüm metin için, seçili bir bölüm için veya siz yazarken kendiliğinden çalışır. Başka bir okunuş
  seçmek veya geri almak için değişen yere tıklayın; geri alma da çalışır. Kitap ve Düzenleme'de **Normox** anahtarı
  vardır. 70 dilin tümünde çalışır ve siz kullanana kadar kapalıdır. İlk kullanımda modelleri (27 MB) indirilir ve
  Mimvox onları güncel tutar.
* **Kitaptaki emin olunmayan sayıların nasıl okunacağını seçin:** **Normox** açıkken Kitap, Normox'un emin olmadığı
  yerleri gösterir. Kitap okunmadan önce başka bir okunuş seçin veya kendinizinkini yazın. Kitabın metninde rakamlar
  kalır.
* **Erkek veya kadın sesi oluştururken seçilir:** Kitap'ta bir rolün yanındaki **Oluştur** artık **Otomatik**, **Erkek**
  veya **Kadın** seçeneklerini soruyor; sesin önündeki seçim kalktı. Erkekler için kadın sesi veya kadınlar için erkek
  sesi bir uyarı gösterir.
* **Diğer bilgisayarlar yardım edebilir:** başka bir bilgisayardaki Mimvox ya da bu bilgisayardaki ikinci bir ekran
  kartı bu bilgisayar için konuşma oluşturabilir; böylece bir kitap, dublaj veya uzun metin aynı anda birkaçında
  hazırlanır. Diğer bilgisayarda **Ayarlar** > **Yardımcı bilgisayarlar** bölümünde **Yardımcı moduna geç** düğmesine
  basın ve gösterdiği adresi burada aynı yere yapıştırın. Metinler ve ses klibi oraya şifreli bir bağlantıyla gider.
  **Ses eğitimi** modülü varsa konuşmaya eğitilmiş bir sesin tınısını da verir; siz kapatmadıkça o ses de kayıtları
  olmadan oraya gönderilir. O bilgisayar kaybolursa iş burada sürer. Bir güvenlik duvarı engel olabilecekse iki
  bilgisayar da bunu söyler. Diğer ağların çoğundan yalnızca kod yeterlidir. Diğer bilgisayarları kullanmak için bu
  bilgisayarda ticari lisans gerekir: bir lisans istediğiniz kadar bilgisayara yeter, yardım eden bilgisayarlara ise
  gerekmez. İkinci bir ekran kartı için lisans gerekmez.
* **Ekransız bir bilgisayardan yardım:** `mimvox-server receive` aynı işi bir sunucuda yapar, Docker imajı da öyle.
* **Başlamayan bir model artık yüklü değil diye gösterilmiyor:** OmniVoice yüklü olduğu hâlde açılamadığında Mimvox
  yüklü olmadığını söylüyordu. Artık modelin başlamadığını söylüyor.
* **Erken duraklatma veya iptalden sonra konuşma devam eder:** Bir kitapta kimin konuştuğu bulunurken ilk saniyelerde
  **Duraklat** veya **İptal** seçilince konuşma, Mimvox yeniden başlatılana kadar duraklatılmış kalıyor ve kuyruktaki
  metinler bekliyordu. Ses modelleri artık yeniden yükleniyor.
* **Konuşanları bulma artık ses eğitimini bozmaz:** bir ses eğitilirken Kitap'ta **Konuşanları bul** seçilince önce
  kendi modeli, sonra ses modelleri eğitimin sürdüğü ekran kartına yükleniyor ve eğitimin belleği yetmeyebiliyordu.
  Kitap artık ses eğitilirken konuşmanın duraklatıldığını söylüyor, ses modelleri hâlâ yüklenirken de biraz sonra
  yeniden denemenizi istiyor; daha önce bulunan konuşanlar saklanır.
* **Başlar başlamaz iptal etmek eğitimi gerçekten durduruyor:** **Eğitimi başlat** düğmesinden hemen sonra **İptal**
  düğmesine basınca **Eğitim** sekmesi eğitimi durmuş gösteriyordu, ama eğitim görünmeden sürüyordu: ekran kartı meşgul
  kalıyor, kuyruk bekliyordu. Artık eğitim duruyor.
* **Aramadan hemen sonra duraklatma veya iptalde konuşma devam eder:** Mimvox bir kitapta kimin konuştuğunu bulduktan
  hemen sonra, ses modelleri yeniden yüklenirken **Duraklat** veya **İptal** seçilince konuşma, Mimvox yeniden
  başlatılana kadar duruyordu. Modellerin yüklenmesi artık tamamlanıyor, duraklatma ve iptal de hemen etkili oluyor.
* **İptal edilen kitap baştan hesaplanır:** **İptal** düğmesinden sonra, bitmemiş bölümlerin silinen sesi kitap yeniden
  okunurken hâlâ sayılıyordu; bu yüzden kitabın süresi ve kalan süre fazla görünüyordu. Artık yalnızca gerçekten var
  olan ses sayılır.
* **Sonradan okunan bölümler kitabın sırasını korur:** bir kitap bazı bölümler işaretlenmeden başlatılıp bunlar sonra
  okunduğunda, M4B'deki bölümler yanlış sırada olabiliyordu ve sonraki bir bölüm aynı başlıklı başka bir bölümün
  dosyasının yerine geçebiliyordu. Artık bir bölümün dosyası baştan beri kitaptaki numarasını taşır: 3. ve 5.
  bölümlerden oluşan kitabın dosyaları 03 ve 05'tir. Eski bir kitap, ona devam ettiğinizde veya bir bölümünü yeniden
  okuttuğunuzda, bölüm listesi hâlâ eskisi gibiyse doğru sırayı alır. Dosyalarının adları değişmez. Listeden bölüm
  kaldırırsanız veya iki bölümün metni aynıysa, sonradan okunan bölümler yine de yanlış yerde olabilir, ama hiçbir
  bölümün dosyasının yerine başkası geçmez. Eski bir kitabın bir bölümü başka bir bölümün metnini çalıyorsa, yeniden
  okutmak için yanındaki ↻ düğmesine basın.
* **Yeniden ekran kartında:** ekran kartında bir kez yer bulamayan bir ses modeli, Mimvox yeniden başlatılana kadar
  işlemcide kalıyor ve kat kat yavaş çalışıyordu. Artık yer açılınca bir sonraki metin, kitap veya dublajla karta
  dönüyor; uzun bir işin ortasında da dönüyor.
* **Linux'ta kullanılabilir bellek varken modeller artık durdurulmuyor:** bir modelin dosyasını diskten yeniden okumak
  bellek yetersizliği sayılıyor ve Mimvox kendi modelini durduruyordu. Mimvox artık bir modeli yalnızca neredeyse hiç
  bellek kalmadığında durdurur.
* **Hazırlanan bir ses veya dosya artık eğitimi engellemiyor:** Mimvox "Ses hazırlanıyor…" derken veya **Düzenleme**
  içinde bir dosya açıldıktan hemen sonra **Eğitimi başlat** seçilince modeller, eğitimin kullandığı ekran kartına
  yeniden yükleniyor ve kartın belleği yetmeyebiliyordu. Artık hazırlık sona eriyor; ses eğitimden sonra, dosya ise
  düzenlemesini başlattığınızda yeniden hazırlanıyor.
* **Ekran kartı doluyken Ukraynaca konuşma:** kartta az boş bellek kaldığında HolosTTS hatayla durabiliyordu. Artık
  işlemciye geçiyor: daha yavaş, ama konuşma üretiliyor.
* **Vurgu düğmesi:** Konuşma'nın Metin modunda, Ukraynaca, Rusça ve Belarusça için imleci bir ünlünün önüne getirin:
  yeni **а́** düğmesi veya **Ctrl+'** (macOS'ta **Cmd+'**) o ünlüye gerçek bir vurgu işareti koyar ya da işareti
  kaldırır. Vurgu ipucu artık Belarusça için de görünüyor; ipucunun altındaki ve **Metin nasıl yazılır** içindeki birer
  satır bu kısayolu belirtiyor.
* **Yalnızca kitabın M4B'si:** bir kitabın tüm bölümleri okunmuş, ama M4B'si hata, iptal veya eksik ffmpeg yüzünden
  yapılmamışsa **Kitabı oku** kapalı kalıyordu. Artık yalnızca M4B'yi yapıyor ve hiçbir bölüm yeniden okunmuyor.
* **Kitap, M4B'nin neyi beklediğini söylüyor:** M4B, kitabın tüm bölümleri okununca yapılır. Kitap artık hâlâ eksik olan
  bölümleri ve işaretlenmemiş kaç bölümün de okunduğunu söylüyor, bu bilgisayardaki ffmpeg M4B yapamıyorsa bunu da
  bildiriyor.
* **Açık kitap yeniden isteniyor:** motor açık olan kitabı veremediğinde bölümleri, Mimvox yeniden başlatılana kadar
  okunmamış görünüyordu. Mimvox artık onu kendiliğinden yeniden istiyor.
* **Veri klasörünün dışındaki motorun modelleri bulunuyor:** konuşma motoru başka bir klasöre kuruluysa oradaki modeller
  kurulu değilmiş gibi görünüyordu. Mimvox artık onları bulup kullanıyor.
* **Kitabı iptal etmek bölümü bekliyor:** bir bölüm yeniden okunmak üzere hazırlanırken kitabı iptal ederseniz veya
  listeden kaldırırsanız biri diğerini geri alabiliyordu. Mimvox artık yalnızca bu hazırlığın bitmesini bekliyor; önce
  bölümü okumuyor.
* **Uzun ses adları tam görünüyor:** dosyalardaki sesin kime ait olduğu sorusunda uzun bir ses adı kesiliyordu. Artık
  sonraki satırda devam ediyor.
* **Yarıda kalan M4B sonrakini bozmuyor:** bir kitabın M4B'si oluşturulurken Mimvox kapatılırsa veya **İptal** düğmesine
  basılırsa, yeniden oluşturunca hazır denilen bozuk bir dosya çıkabiliyor ya da hiç dosya çıkmıyordu. Artık her deneme
  kendi dosyasına yazıyor ve Mimvox, AAC destekli ffmpeg'in olmadığını yalnızca gerçekten yoksa söylüyor.
* **Yapay zekâ asistanları daha fazlasını yapabiliyor:** MCP ile bağlanan bir asistan Stüdyo'daki bir parçaya veya bir
  bölümüne başka bir ses verebilir, tasarlanan bir ses için başka bir dilde klip oluşturabilir, bir metindeki sayıları
  Normox ile sözcüklerle yazabilir ve kitaptaki emin olunmayan sayıların nasıl okunacağını seçebilir. Programlar için:
  `/v1/audio/speech` artık `normox` alıyor.
* **Başka programlar ve yapay zekâ asistanları da kuyruğu kullanıyor:** Başka bir programın veya yapay zekâ asistanının
  gönderdiği iş artık Mimvox meşgul olduğu için reddedilmiyor, sizin işlerinizle aynı kuyrukta bekliyor. **Kuyruk**
  sekmesinde görünür, orada onu kaldırabilir veya durdurabilirsiniz; yeniden başlatmadan sonra da devam eder. Programlar
  bunu `/rpc` içinde `"queue": true` ile ister.
* **Oluştur'a ikinci kez basmak konuşmayı durdurmuyor:** Konuşma sekmesinde **Oluştur** düğmesinin yerine **Durdur**
  gelir; bu yüzden **Oluştur** düğmesine çift tıklamak konuşmayı başlatıp hemen durduruyordu. Mimvox artık **Oluştur**
  düğmesinden hemen sonraki ilk anda **Durdur** düğmesine basılmasını yok sayıyor.
* **Bütün bir kitabı başka bir sesle yeniden okuma:** bitmiş veya duraklatılmış bir kitap için başka bir ses seçin; **12
  bölümün tümünü yeniden oku**, okunmuş bölümleri şimdi seçili seslerle yeniden okur. 0.9.0'dan beri uygulamada buna
  ulaşılamıyordu ve her bölümün ayrı ayrı yeniden okunması gerekiyordu. Kitabın bir sesi silinmişse veya
  kullanılamıyorsa bölümler yeniden okunurken artık kaybolmaz: Mimvox önce bunu denetler ve eski dosyaları korur.
* **Yardım eden bilgisayar ne yaptığını söylüyor:** penceresi diğer bilgisayar için ne kadar konuşma oluşturduğunu ve ne
  kadar hızlı olduğunu gösterir, ses modelini ne zaman hazırladığını veya sonraki parçayı ne zaman beklediğini söyler.
* **Kitap yalnızca işaretli bölümleri okur:** duraklatılmış bir kitapta bölümlerin işaretini kaldırın, kitap onlar
  olmadan devam eder; ilerleme, uzunluk ve kalan süre yalnızca işaretli bölümleri kapsar. Okuma sırasında kitap ekranı
  her bilgisayarın ne yaptığını, ne kadar konuşma oluşturduğunu ve ne kadar hızlı olduğunu gösterir.
* **Yanlış anda durdurulan kurulum onarılabiliyor:** kurulum paketleri değiştirirken **İptal** düğmesine basılırsa bir
  ses modeli artık başlamayabiliyordu ve kurulumu yeniden çalıştırmak işe yaramıyordu. Artık bir sonraki kurulum bunu
  düzeltiyor.

## 0.13.3

* **Rusça metinde vurgu işaretleri Chatterbox'a ulaşıyor:** Chatterbox tüm harfleri küçük harf olarak okur; bir vurgu
  işareti (vurgulu ünlüden önce + ya da akut) ona büyük harf olarak ulaşıyor ve bu yüzden kayboluyordu. Artık
  Chatterbox'a ünlüden sonra bir akut olarak ulaşıyor.
* **Sayıya bitişik harf:** Ukraynaca, Rusça ve Belarusçada bir sayıya bitişik yazılan büyük harf (5А sınıfı, 12А
  numaralı ev, Ту-154А) sayıyla birleşiyor ve vurgulu ünlü olarak okunuyordu. Artık ayrı okunuyor: п'ять А.
* **Vurgu işaretleri daha çok yerde çalışıyor:** büyük harfle yazılan vurgu (замОк) artık HolosTTS ve Chatterbox'a da
  ulaşıyor, tamamı büyük harfli bir sözcükteki işaret (ЗАМ+ОК) artık kaybolmuyor ve bir sayının yanındaki işaretli
  sözcük dilbilgisini koruyor: 5 тр+авня.
* **OmniVoice'un fonemleri doğru okunuyor:** [B EY1 S] içindeki vurgu rakamları sözcük olarak okunuyordu.
* **Chatterbox ile Türkçe:** ı artık i'ye dönüşmüyor.
* **Farsça ve Hint dillerindeki kitaplar:** yazımın parçası olan görünmez birleştirme karakterleri içe aktarırken artık
  silinmiyor.
* **Ticari modda daha az etiket:** yalnızca kişisel kullanım için olan bir model ya da modül gri görünür ve imleç
  üzerine gelince nedenini söyler; yanındaki “Yalnızca kişisel kullanım” etiketi kalktı.
* **Modül kurmak uygulamayı durdurmuyor:** bir modül kurulurken konuşma motoru çalışmaya devam ediyor, böylece kayıtlar
  silinebilir ve konuşma üretilebilir; kurulum ve süren iş bitince yeniden başlıyor.
* **İkinci kurulum önerisi yok:** bir modül kurulduktan sonra ekranlar birkaç saniye boyunca onu yeniden kurmayı
  önermiyor.
* **Doğru indirme ilerlemesi:** bir model indirmesi yalnızca kendi dosyalarını sayıyor; diğer programların diske
  yazdıkları onu artık şişirmiyor ve çubuk artık %97'de durmuyor.

## 0.13.2

* **Mac App Store sürümünün lisans metni:** artık Mimvox'u App Store'da yayımlayan Vadym Hevlich'i orada lisansı veren
  taraf olarak belirtiyor. Başka hiçbir şey değişmiyor; diğer sürümlerde de değişiklik yok.

## 0.13.1

* **VoxCPM2 ile çok daha fazla dilde ses tasarımı:** dots.tts de kuruluysa, VoxCPM2'ye anlattığınız ses Ukraynaca, Çekçe
  ve Rumence gibi dilleri de ana dili konuşurunun telaffuzuyla konuşur. Ticari modda da çalışır.
* **Tasarım'daki dil listesi daha çok bilgi veriyor:** her dilin ne kadar net konuşulduğunu ve dots.tts gerekip
  gerekmediğini gösterir. Bunu gerektiren bir dil ya da kurulu olmayan bir model seçerseniz Tasarım onu kurmayı önerir.
* **dots.tts artık çok daha az sessiz klip üretiyor:** ara sıra cümle yerine birkaç saniyelik sessizlik döndürüyordu.
* **API uyarısı moda uyuyor:** ticari modda API'yi açarken artık ticari kullanımın yasak olduğu yazmıyor.
* **Tek dosyada bir ses:** Bir sesteki **Dosyaya kaydet…**, onu referans klipleri ve eğitilmiş modeliyle birlikte tek
  bir `.mimvoice` dosyası olarak kaydeder. Başka bir bilgisayarda **Ses modeli içe aktar…** > **Ses dosyası aç…** ile
  açılır.

## 0.13.0

* **Rusça için vurgu ipucu:** **Stil** > **Dil** altında Rusça seçildiğinde Konuşma ve Kitap, bir kelimenin vurgusunun
  nasıl işaretleneceğini gösterir: vurgulu ünlüden önce +, örneğin м+ука.
* **Seste Mimvox'un kendi işareti:** üretilen konuşma artık Resemble AI'ın Perth filigranı yerine çok küçük ses düzeyi
  değişiklikleri taşır; böylece Mimvox kendi konuşmasını tanıyabilir. Chatterbox'ın konuşması Perth'i de taşımaya devam
  eder.
* **Dosya denetleme:** **Ayarlar** > **Dosya denetle**, bir ses ya da video dosyasının sesinde bu işareti arar ve nerede
  duyulduğunu söyler. İnternetsiz çalışır. 0.12.3 veya daha eski sürümlerle yapılan dosyalarda okunabilen bir işaret
  yoktur.
* **Ticari kullanım için lisans:** pencerenin üstündeki yeni **Kişisel** / **Ticari** anahtarı, bir kez satın alınan
  lisansla ürettiklerinizi satmanızı sağlıyor: [ticari lisans](https://hevlich.com/mimvox/commercial). Ticari mod
  OmniVoice'u, onunla tasarlanan sesleri ve tam doğru Ukraynaca kelime vurgusunu soluk gösterir ve lisans numaranızı bu
  modda ürettiğiniz konuşmaya yazar. Kişisel mod ücretsiz kalır. Ticari mod için ticari kullanıma izin veren bir ses
  modeli gerekir, örneğin ZONOS3-Mini (2,7 GB): yalnızca OmniVoice varsa önce birini kurun.
* **`mimvox-server` ile ticari lisans:** `mimvox-server licence` bir lisansı yükler, modu seçer ve durumu gösterir.
  Ticari mod seçiliyse sunucu geçerli bir lisans olmadan başlamaz.
* **Lisans hakkında küçük bir kart:** lisans yoksa uygulama bunu köşede günde en fazla bir kez, açılıştan 5–10 dakika
  sonra gösterir; çalışırken hiç göstermez. **Bir daha gösterme** kartı kalıcı olarak kaldırır.

### Önemli değişiklikler

* **Eski sürümler:** Güncellemeler penceresi artık bu sürümden önceki sürümleri sunmuyor. Onlarda ne Kişisel ve Ticari
  modlar ne de lisans var. Eski sürümler [sürüm sayfasında](https://github.com/tarpetos/mimvox/releases) duruyor.

## 0.12.3

* **ZONOS3-Mini Mac'te anlaşılır konuşuyor:** Apple Silicon'da çoğunlukla anlamsız şeyler söylüyor ve bunun için
  dakikalar harcıyordu. Artık orada işlemcide çalışıyor; bu model için işlemci, Mac'in GPU'sundan birkaç kat daha hızlı.
* **Sayılar, tarihler ve saatler doğru okunuyor:** dillerin çoğunda yeni bir cümleden önceki sayı ikiye bölünüyordu
  ("2026. Sonra", "iki yüz iki, 6" gibi duyuluyordu); `28. října` ve `28. Oktober` gibi tarihler de öyle. Tarihler
  (`28.10.2026`), saatler (`17:45`), büyük sayılar (`1.250.000`) ve aralıklar (`10–20`), Mimvox'un sayıları sözcüklere
  çevirdiği 39 dilde artık insanların söylediği gibi okunuyor.
* **Çekçe birimler ve kısaltmalar tam okunuyor:** `799 Kč`, `15 %`, `130 km/h`, `např.`, `atd.` ve `ul.` harf harf
  okunuyor ya da gürültü gibi duyuluyordu. Artık doğru biçimdeki sözcükler olarak okunuyorlar; `2 knihy` ("dvě knihy"),
  `do 5 km` ve `Karel IV.` da öyle.
* **Uygulama Çekçe:** her ekran, konuşma motorunun mesajları, sürüm notları ve README. Çekçe bir sistemde ilk açılışta
  bu dil seçilir; üst çubuktaki bayrakla bu dile geçilir.
* **Ses eğitimi git olmadan da Intel GPU'yu kullanır:** kurulum, eğitimi Intel GPU'lar için yalnızca git olan bir
  bilgisayarda hazırlayabiliyordu; diğerlerinde eğitim işlemcide çalışıyordu. Intel GPU'lu bir bilgisayarda kurulu
  Mimvox, kurulumu yeniden çalıştırmanızı ister. GPU eğitimin bir adımını yapamadığında işlemci devam eder. Intel GPU'da
  eğitim artık daha hızlı ve daha az bellek kullanıyor.

## 0.12.2

* **Modül kurulurken artık yanlış hata yok:** her sekme motorun çalışmadığını söylüyor ve **Yeniden dene** düğmesine
  basılmasını istiyordu, oysa ekranda bu düğme yoktu. Uygulama artık kurulumun sürdüğünü ve motorun kendiliğinden
  yeniden başlayacağını söylüyor.
* **ZONOS3-Mini kısa cümleleri bir kez söylüyor:** 3-5 kelimelik bir cümle, özellikle Amerikan aksanıyla, çoğu zaman iki
  kez söyleniyor veya anlaşılmaz seslerle bitiyordu.
* **ZONOS3-Mini stil işaretleri İngilizcede çalışıyor:** aksan dönüştürücü `[whisper]`, `[shout]`, `[sad]`, `[happy]` ve
  `[angry]` işaretlerinin etkisini siliyordu. ZONOS3-Mini kayıttan yalnızca sesin tınısını alır; bu yüzden artık o
  dönüştürücü olmadan konuşuyor ve onun için **Aksan** seçeneği gösterilmiyor.
* **Sesi dönüştür eğitilmemiş bir sesle çalışıyor:** dosya, sesin kısa örneğinden **Anadil aksanı** modülünün
  dönüştürücüsüyle dönüştürülür. Eğitilmiş bir ses yine kendi modelini kullanır ve daha benzer olur; bu yüzden mod,
  eğitimi önerir ve bunun için bir düğme gösterir.
* **API ayarları tamamen çevrildi:** bağlantı noktasının yanındaki düğme (**Uygula**) ve API'nin neden başlatılamadığını
  anlatan iletiler her dilde İngilizce kalıyordu.
* **ZONOS3-Mini hiçbir şeyi atlamıyor ve gerçekten bağırıyor:** bazı seslerde ara sıra cümle yerine sessizlik çıkıyor,
  bir iki kelimelik bir satır da çoğu zaman anlamsız seslerle bitiyordu. Her stil işareti artık farklı duyuluyor:
  `[whisper]` gerçek bir fısıltı, `[sad]` daha kalın, yavaş ve sessiz, `[happy]` ve `[angry]` artık bağırmıyor,
  `[shout]` ise bağırıyor.
* **Eksik bir parçayla ilgili mesajlar, uygulamada ne yapılacağını söylüyor:** çeviri, müzik kaldırma ve anadil aksanı
  için kurulumu ya da betiklerini gösteriyorlardı. Artık **Ayarlar** > **Modüller** bölümünü gösteriyorlar.
* **Anadil aksanı artık yarı yarıya daha az yer kaplıyor:** modül 2 GB yerine 1,1 GB. Seed-VC yerine Chatterbox'ın ses
  dönüştürücüsünü kullanıyor ve dosyasını **Chatterbox** modülüyle paylaşıyor. Güncellemeden sonra uygulama kurulumu bir
  kez çalıştırmanızı ister; kurulum ardından eski dönüştürücüyü siler.
* **ffmpeg güvenilir biçimde kuruluyor:** Windows ve Linux'ta kurulum, en yeni ffmpeg derlemesi sunucusunda
  değiştirilirken "HTTP Error 404" ile başarısız olabiliyordu. Artık tek bir sabit derlemeyi, ffmpeg 9.1'i alıyor ve
  dosyayı kullanmadan önce denetliyor.

## 0.12.1

* **Model kurulumu artık donmuş gibi görünmüyor:** 0.12.0'da indirme sürerken ilerleme 1,3 GB'de duruyordu. Kurulum
  artık indirmeden önce gerçek boyutu sunuculara soruyor ve uygulama hangi modelin kurulduğunu gösteriyor. **İptal**
  sonrasında bir sonraki deneme yalnızca kalanı sayıyor.
* **Modüllerin gerçek boyutları:** her modülün yanındaki boyut artık bilgisayarınızın daha indirmesi gereken miktardır
  (sunuculara sorulur) ya da modül kaldırılınca boşalacak alandır. Uygulama önceden sabit sayılar gösteriyordu.

## 0.12.0

* **İki yeni ses klonlama modeli:** ZONOS3-Mini (3,7 GB, 43 dil) OmniVoice'tan daha hızlıdır ve `[whisper]`, `[shout]`,
  `[sad]`, `[happy]` ile `[angry]` işaretlerine uyar. dots.tts (6,6 GB, 52 dil) yaklaşık 2 kat daha yavaştır. İkisi de
  ekran kartında ve işlemcide çalışır. **Ayarlar** > **Modüller** bölümünden kurabilirsiniz.
* **Docker'da Mimvox:** `ghcr.io/tarpetos/mimvox` imajı yerel API'yi ve MCP sunucusunu penceresiz çalıştırır; NVIDIA
  kartta veya işlemcide çalışır, modeller bir birimde durur.
* **Ekransız bir sunucuda kurulum:** Linux paketi artık [On a
  server](https://github.com/tarpetos/mimvox/blob/master/docs/usage.md#on-a-server) bölümünde anlatıldığı gibi
  terminalden kurulabilir; önceden kurulum uv'yi bulamadığı için duruyordu. Ekran olmadan başlatılan `mimvox` artık
  çökmek yerine bunu söyler, `mimvox --version` de sürümü yazdırır.
* **.deb için güncellemeler:** `.deb` kurulumu artık diğerleri gibi güncellenir. Uygulamadaki **Güncelle** yeni sürümü
  parola sormadan kurar, `apt upgrade` de onu getirir. Bunun için paket kendi imzalı paket kaynağını ekler; şu anki
  sürümün son bir kez elle güncellenmesi gerekir.
* **Sekmeler anında değişir:** Ses, Konuşma, Düzenleme ve Tasarım arasında geçişte artık 4K ekranda yavaş ve takılarak
  çalışan solma efekti yok.
* **Sıçramadan silme:** bir sesi veya Tasarım'daki bir denemeyi sildikten sonra listenin kalanı kayarak yerine oturur ve
  listedeki sonraki ses etkin olur. Denemelerin oynatma düğmelerinin artık bir çerçevesi var.
* **MP3, MP4 ve diğer biçimler Mac'te açılıyor:** Mimvox orada ffmpeg'i, Homebrew'unkini bile, bulamıyor ve WAV, FLAC,
  OGG ve AIFF dışındaki her şeyi reddediyordu. Kurulum artık kendi kopyasını yükler, kopyası olmayan uygulama da
  kurulumun yeniden çalıştırılmasını ister. Bir dosya reddedildiğinde bilgisayarınızda çalışan biçimler belirtilir
  ([#360](https://github.com/tarpetos/mimvox/issues/360)).
* **Düzenleme'de daha iyi çeviri:** Çevir ve seslendir artık NLLB-200 yerine Hy-MT3 (Apache-2.0) kullanıyor. Neredeyse
  hiç cümle atlamıyor ve çoğu dilde daha doğru. Bir sonraki güncelleme onu indirir (1,4 GB, daha iyi çeviriyle 5,1 GB
  daha) ve eski modelleri siler. Boşnakça, Hırvatça olarak çevrilir.
* **Üç yeni dil:** Mimvox, OmniVoice veya dots.tts ile Guceratça, Oriya dili ve Makedonca konuşuyor; bu dillerde ses
  kaydetmek için okuma metinleri de var.
* **OmniVoice olmadan da tüm diller:** VoxCPM2, Chatterbox, ZONOS3-Mini ve dots.tts birlikte 70 dilin tamamını
  konuşuyor. [Her modelin her dili ne kadar net konuştuğu](https://github.com/tarpetos/mimvox/blob/master/docs/voice-benchmark.md).
* **19 dilde daha doğru dökümler:** İsteğe bağlı Omnilingual ASR (3,9 GB), Whisper'ın yanlış yazdığı Gürcüce, Birmanca,
  Khmerce, Laoca, İbranice, Bengalce, Malayalam dili ve 12 dili daha doğru yazıya döker: sesin kopyalandığı ses
  örneğindeki sözler ve **Düzenleme**'deki dökümler. Uygulama, böyle bir dil seçildiğinde bunu önerir; modül **Ayarlar**
  > **Modüller**'de de var.
* **API ve yapay zekâ asistanları daha fazlasını yapabiliyor:** MCP araçları uygulamanın konuşma seçeneklerini (kalite,
  ifade gücü, ses benzerliği, anadil Amerikan aksanı, kesin Ukraynaca vurgu) ve `dub_video` içinde model ile çevirmeni
  alıyor; `dub_video` artık ses dosyalarını da seslendiriyor. Yeni araçlar bir sese her dil için örnek veriyor
  (`voice_sample`) ve bir kitaba bölüm ekliyor, bölümleri yeniden okuyor ya da ayarlarını değiştiriyor (`manage_book`);
  `voice_recordings` bir kayıttan gürültüyü siliyor. OpenAI uyumlu API yalnızca kurulu modelleri listeliyor, aynı
  seçenekleri alıyor ve `/v1/audio/transcriptions` ile konuşmayı yazıya döküyor.
* **Chatterbox cümleleri tamamlıyor:** Çince, Japonca ve Korece uzun cümleler yarıda kesiliyordu.
* **Anadil aksanı artık kaydınızdan daha yüksek değil:** 6 dB'ye kadar daha yüksek çıkıyordu ve en yüksek sesler
  kırpılıyordu.
* **Daha temiz müzik kaldırma:** Düzenleme ve ses referansları artık sesi ve müziği Hybrid Demucs yerine Mel-Band
  RoFormer ile ayırıyor. Hem ses hem de arka plan daha temiz çıkıyor. Daha yavaş: 10 dakikalık ses, RTX 4070'te yaklaşık
  20 saniye, ekran kartı olmadan 20 dakikadan fazla sürüyor. Bir sonraki güncelleme yeni modeli indirir (0,9 GB) ve
  eskisini siler.
* **Otomatik en anlaşılır modeli seçer:** Konuşma, Kitap ve Düzenleme'de **Otomatik**, artık listedeki ilk modeli değil,
  ölçümlerimize göre o dili en anlaşılır konuşan yüklü modeli kullanır. Hep aynı modeli kullanmak için onu adıyla seçin.
* **Kitap'ta düzgün satırlar:** uzun bölümleri ayırma satırı ve bekleme listesi satırı artık ayırıcı çizgilerin tam
  ortasında duruyor.
* **Daha anlaşılır kitap listesi:** hiçbir şey okunmadan duran kitap artık “0 sn” yerine “henüz okunmadı” gösteriyor ve
  satır, sayı ile birimi arasında bölünmüyor.
* **Her modelin kalitesi ve hızı:** Model menüsü, her modelin seçilen dili ne kadar anlaşılır konuştuğunu (**İyi**,
  **Orta** veya **Zayıf**) ve ne kadar hızlı olduğunu gösterir. Konuşma ve Düzenleme'deki dil listesi de her dilin
  anlaşılırlığını gösterir. Anlamını görmek için işaretçiyi etiketin üzerinde tutun. Hepsi kendi ölçümlerimize dayanır.

## 0.11.1

* **openSUSE ve sertifikaları Ubuntu'dan farklı yerde tutan diğer Linux sistemlerinde kurulum:** AppImage modelleri
  indirir; önceden her indirme `FileNotFoundError` ile başarısız oluyordu.
* **Yerel API ve MCP yeniden uygulamayla aynı düzeyde:** hatalar `reason` değerini bildirir (örneğin `loading` veya
  `path.denied`), API'nin `/docs` adresindeki açıklaması AMD ve Intel ekran kartlarını, tüm bileşenleri ve bir kitabın
  okunmaya devam ettiği ayarları kapsar, yapay zekâ asistanları da motorun her yöntemini bilir.

## 0.11.0

* **Daha iyi gürültü giderme yalnızca ekran kartında çalışır:** bir ses eğitilirken ya da kartta yer yokken temizlenen
  bir kayıt işlemcide Inworld Voice Isolator'a gidiyor, motorun beklediğinden uzun sürüyor (AMD derlemesiyle bir
  dakikalık konuşma için onlarca dakika) ve başarısız oluyordu. Artık bu kopyayı yerleşik gürültü giderme birkaç
  saniyede yapıyor ve ekran kartı olmayan bir bilgisayar bu modülü artık kurmuyor.
* **Windows'ta AMD ekran kartları:** Radeon RX 6000 ve daha yeni kartlar, AMD'nin PyTorch ROCm sürümüyle Mimvox'u
  Windows'ta ekran kartında çalıştırır. İşlemciye kurulmuş bir kurulum bir sonraki güncellemede karta geçer.
* **Intel ekran kartları, yeni ve henüz gerçek donanımda test edilmedi:** Intel Arc kartları ve Arc grafikli Core Ultra
  işlemciler Mimvox'u Windows ve Linux'ta ekran kartında çalıştırır. Sizde varsa lütfen nasıl gittiğini
  [#233](https://github.com/tarpetos/mimvox/issues/233) üzerinden anlatın.
* **Kurulum `--backend cuda|rocm|xpu|cpu` alır:** kendi bulamadığı bir kart için.
* **Yarıda kalan bir modül bir sonraki denemede kurulur:** Ses eğitimi veya Anadil aksanı eklenirken dosyaları açılırken
  işlem durduğunda (İptal, uygulamanın kapanması, çökme), sonraki her deneme bir saniye içinde başarısız oluyor ve
  uygulama yalnızca "yüklenirken bir sorun oluştu" gösteriyordu. Kurulum artık modülü kalan dosyaların üzerine
  tamamlıyor.
* **Modüller, PATH'te önce başka bir git olsa da kurulur:** Windows'ta başka bir programın git'i (örneğin
  devkitPro'nunki) `PATH` içinde Git for Windows'tan önce geldiğinde ve GitHub'ın sertifikasını doğrulayamadığında Ses
  eğitimi veya Anadil aksanı eklemek hemen başarısız oluyordu. Git modülün kaynak kodunu indiremezse kurulum artık onu
  arşiv olarak indiriyor.
* **Kurulum bir günlük tutuyor:** kurulumun yüklerken, güncellerken veya veri klasörünü taşırken yazdığı her şey artık
  veri klasöründeki `logs/setup.log` dosyasına yazılıyor (veri klasörü kullanılamıyorsa Mimvox'un ayar klasörüne),
  başarısız bir kurulum ya da modül yüklemesi de nedenin okunabilmesi için Günlüğü aç düğmesini gösteriyor.
* **Kaldırma, adı İngilizce olmayan veya yolu uzun bir veri klasörünü siliyor:** Windows'ta konuşma motorunu ve
  modellerini ya da her şeyi kaldırmak, yolunda Kiril gibi harfler olan (`D:\Мої голоси\дані`) veya 260 karakterden uzun
  olan veri klasörüne dokunmuyordu; bu yüzden diskte onlarca gigabayt kalıyordu.
* **Yolunda `:` olan bir veri klasöründe güncellemeler:** Linux ve macOS'ta uygulama, veri klasörünün yolunda `:`
  olan bir kurulumu (örneğin `~/old:install`) güncelleyemiyordu: kurulum hemen duruyor ve uygulama yalnızca genel bir
  hata gösteriyordu. Uygulama artık böyle bir kurulumu `setup.sh` ile aynı şekilde güncelliyor.
* **Yolları sistem denetliyor:** kullanılamayan bir dosya, klasör ya da dosya adı (dosya beklenen yerde bir klasör,
  Windows'un değiştireceği bir ad, örneğin sonu noktayla biten, Windows için fazla uzun bir yol, var olmayan bir klasör)
  artık teknik bir hata, çökme ya da başka bir klasöre kaydedilen bir dosya yerine açık bir cümleyle reddediliyor.
* **`MIMVOX_FFMPEG` ve `MIMVOX_UV` katı:** biri ayarlıysa ve hiçbir ffmpeg ya da uv göstermiyorsa Mimvox bunu söyler ve
  başlamaz, sessizce başka bir kopyayı kullanmaz; diğer `MIMVOX_*` klasör ve dosya ayarları da aynı şekilde denetlenir.
* **Bozuk bir kurulum konumu kaydı başlangıç ekranını açar:** Mimvox'un nereye kurulduğunu kaydeden `location.toml`
  okunamıyorsa ya da kullanılamayan bir klasör gösteriyorsa, uygulama kurulum konumunu yeniden seçmek için bir uyarıyla
  başlangıç ekranını açar ve kurulum durur; ikisi de varsayılan klasörü kullanmaz.
* **Yollar diğer programlara olduğu gibi ulaşır:** ffmpeg, uv, motor ve dosya yöneticisi aynı dosya olarak okudukları
  bir yol alır; kendi `PATH` ve `PYTHONPATH` girdileriniz değişmeden kalır; verileri taşımak, çalışma ortamını kaldırmak
  ve programı kaldırmak 260 karakterden derin klasörlerde de çalışır. Adında `;` (Windows) veya `:` (Linux, macOS) olan
  bir klasör seçildiğinde bir cümleyle reddedilir, çünkü içindeki programlar bulunamaz. Bir bağlantı (symlink) üzerinden
  ulaşılan veri klasörü artık diğerleri gibi taşınır ve başarısız bir taşıma Mimvox'u eski klasörde bırakır.
* **Dolu disk, kullanımdaki dosya veya kaybolan veri klasörü açıkça söylenir:** Mimvox çalışırken disk dolduğunda, başka
  bir program bir dosyayı tuttuğunda, bir klasör salt okunur olduğunda veya veri klasörünün sürücüsü kaybolduğunda bunu
  "Bir şeyler ters gitti" yerine anlaşılır bir cümleyle söyler; yarıda kesilen bir sonuç, dışa aktarım veya altyazı
  bitmiş gibi geride kalmaz. Dolu bir diske WAV olarak dışa aktarmak, orada zaten olan dosyayı korur; ayarlar
  kaydedilemediğinde (dolu disk, salt okunur sürücü) bir uyarı bunu söyler ve eski ayarlar olduğu gibi kalır.
* **Duran bir veri taşıma yeniden çalıştırılabilir:** Disk dolduğu için ya da durdurulduğu için duran bir veri klasörü
  taşıması, yeniden çalıştırıldığında tamamlanır ve çalışma ortamının hiçbir dosyası yarım kalmaz; salt okunur bir
  sürücüde bir parçayı kaldırmak teknik bir hata yerine bir mesajla biter.
* **Silinmesi duran bir ses listede kalır:** Sildiğiniz bir sesin dosyasını başka bir program tuttuğunda ses,
  silinebilene kadar listede kalır ve uygulama nedenini söyler.
* **Motorun belirttiği dosyalar da denetlenir:** Motorun yanıtındaki bir sonuç veya başka bir dosya, uygulama
  kullanmadan önce sistemce denetlenir; kullanılamayan bir dosya bir cümleyle reddedilir.

## 0.10.5

* **uv 0.13.13:** Yükleyiciler ve `setup.sh` / `setup.cmd` artık 0.12.18 yerine uv 0.13.13 içeriyor; 0.12.18, bazı
  argümanlarda boşluk içeren yolları hâlâ kesen eski bir serinin son sürümüydü.
* **Windows'ta kurulum konumu:** Yolu Windows için fazla uzun olan bir veri klasörü (uzun yollar kapalıyken 80
  karakterden fazla), kurulumun yarıda başarısız olması yerine artık hemen açık bir cümleyle reddediliyor; yapıştırılan
  konumun etrafındaki tırnaklar atılıyor ve uygulama motorunu yolunda `;` olan bir klasörden de başlatıyor.
* **Uzun kitaplar artık belleği tüketmiyor:** Duyulmayan filigran, işaretlediği her konuşma parçası için yaklaşık 20 MB
  bellek tutuyordu; bu yüzden uzun bir kitap birkaç saat içinde bilgisayarın tüm belleğini doldurabiliyordu ve
  Windows'ta masaüstü yanıt vermez hâle gelebiliyordu. Filigran artık kitap ne kadar uzun olursa olsun 1 GB'ın altında
  kalıyor.
* **Windows'taki bellek koruması yalnızca Windows'un gerçekten büyütebileceği disk belleği dosyasını sayıyor:**
  Windows'un yönettiği bir disk belleği dosyasının RAM'in üç katına çıkabileceğini varsayıyordu, ancak Windows onu
  diskinin sekizde birinde durduruyor; bu yüzden koruma, Mimvox'un bilgisayarda olandan fazla bellek kullanmasına izin
  verebiliyordu.

## 0.10.4

* **Kurulum Windows'ta yeniden çalışıyor:** 0.10.2 ve 0.10.3'te yüklü uygulama Windows'ta konuşma motorunu ve ses
  modellerini kuramıyordu ("invalid value ... for '--constraints'"). Uygulama klasörünü kuruluma Windows'un uzun
  `\\?\D:\...` biçiminde veriyordu ve kurulum bunu hatalı bir dosya adresine çeviriyordu. Linux ve macOS etkilenmedi.
* **Uzun bir kitapta bekleme listesi notu en baştan görünüyor:** Kitap, buluttaki daha hızlı okuma notunu yalnızca
  oluşturma süresi bilindiğinde gösteriyordu; bu yüzden Mac'te ve hız tahmini olmayan modellerde not ancak ilk bölümden
  sonra görünüyordu. Hız henüz bilinmiyorsa not artık, kitap bilgisayarın ulaşabileceği her hız için uzunsa görünüyor:
  Mac'te ya da işlemcide yarım saatten uzun ses, ekran kartında beş saatten uzun ses. Oluşturma süresi yine yalnızca
  bilindiğinde görünüyor.

## 0.10.3

* **Kitap oluşturma süresi yeniden doğru:** 0.10.2 her okuma biçimi için tek bir ölçülmüş hız tutuyordu; bu yüzden
  HolosTTS'nin gerçek zamandan yaklaşık 50 kat hızlı okuduğu Ukraynaca bir kitaptan sonra, OmniVoice ile okunan
  İngilizce bir kitap saatler yerine dakikalar gösteriyordu. Ölçülmüş hız artık yalnızca aynı model, kalite, ses, dil ve
  ses sayısı için geçerli; başka ayarlarla Kitap, bir bölüm okunana kadar ekran kartına göre tahmini gösteriyor. Hiç
  bölüm seçilmemişse süre göstermiyor.
* **Güncellemeden sonra yeniden başlatma:** AppImage'ın menüdeki satırı, yeni sürüm kurulur kurulmaz onu gösteriyor;
  güncelleme kapanışta kurulduğunda da öyle. Yeniden başlatılan uygulama da bazen açılmamak yerine eskisinin kapanmasını
  bekliyor.

## 0.10.2

* **Kurulum boşluk içeren klasörlerde çalışıyor:** Mimvox ya da veri klasörü `D:\Program Files` gibi boşluk içeren bir
  yoldayken konuşma motorunun ve ses modellerinin kurulumu "File not found" hatasıyla başarısız oluyordu. Windows,
  macOS ve Linux'ta düzeltildi.
* **Alışılmadık karakterler içeren diğer yollar:** adında ya da klasöründe `%` bulunan fotoğraflar artık görünüyor ve
  videolara giriyor; Windows'ta **Klasörde göster**, yolunda boşluk ya da virgül olan dosyayı da seçiyor; kaldırma
  programı `D:\Тарас\mimvox` gibi ASCII dışı harfler içeren bir veri klasörünü de buluyor; karakter sesleri de böyle
  klasörlerden başlıyor; AppImage'ın Linux menüsündeki satırı, ev klasörünün adında `%` olsa da uygulamayı başlatıyor.
* **Linux'ta ffmpeg artık GitHub'dan geliyor:** ffmpeg kurulu değilse kurulum taşınabilir bir sürümünü indirir.
  İndirildiği site sık sık zaman aşımına uğruyordu, bu yüzden bu adım başarısız oluyordu; kurulum artık
  Windows'takiyle aynı sürümleri alıyor.
* **Bir işin ne kadar süreceği, başlamadan önce:** Kitap, seçilen bölümlerin hazırlanma süresini önce ekran kartına ya
  da işlemciye göre, bir bölüm okunduktan sonra da bu bilgisayarın gerçek hızına göre gösterir. Konuşma, bir dakikadan
  uzun konuşmalarda süreyi kelime sayısının yanında gösterir; Eğitim, bir eğitimin bu bilgisayarda ne kadar sürdüğünü
  söyler; Düzenleme ise bir seslendirmeden önce süreyi önceki sonuçlara göre verir.
* **Planlanan tek seferlik lisans için bekleme listesi:** Kitap (30 dakikadan uzun işlerde), Eğitim ve "GPU
  bulunamadı" bildiriminde, bir web sayfası açan **Bekleme listesine katıl** düğmesiyle bir satır var; uygulamanın
  kendisi hiçbir şey göndermez. **Bir daha gösterme** bu satırı kalıcı olarak gizler. Mimvox'un kendisi ücretsiz
  kalıyor.
* **OmniVoice altı dil daha konuşuyor:** İbranice, Malayca, Tagalogca, Kmerce, Laoca ve Birmanca artık VoxCPM2 ya da
  Chatterbox olmadan da çalışıyor. VoxCPM2 kuruluysa Otomatik ve Tasarım, İbranice, Kmerce, Laoca ve Birmanca için
  yine VoxCPM2'yi seçer, çünkü bu dillerde o daha anlaşılır konuşuyor.
* **Sürüm notları da dil değişikliğini izliyor:** Güncellemeler penceresi notları, yeniden başlatılana kadar
  uygulamanın açıldığı dilde gösteriyordu. Oynatıcı başlıkları, kayıt notları, kurulum ve eğitim mesajları ile API
  portu hatası da artık hemen değişiyor.

## 0.10.1

* **Kaydedilen çekimden arka plan gürültüsünü giderme:** kaydedilmiş bir çekimde **Kaydı dinle** düğmesinin yanında bir
  **Orijinal | Gürültüsüz** anahtarı vardır. **Gürültüsüz**, eğitimde, referans klipte ve Konuşma'da arka plan gürültüsü
  giderilmiş bir kopyayı kullanır; **Orijinal**, kaydı değiştirilmemiş hâliyle geri getirir. Gürültü siz kayıt yaparken
  giderilir (Ceva'nın DPDFNet2'si; DeepFilterNet tabanlı, işlemcide çalışan 10 MB'lık bir model), böylece ekran kartı
  olmayan bir bilgisayarda bile kaydı durdurduğunuzda kopya hazırdır. Çekim çalarken geçiş yapınca çalma aynı yerden
  sürer, bu yüzden ikisini karşılaştırmak kolaydır. Ayarlar > Modüller'deki isteğe bağlı **Daha iyi gürültü giderme**
  bileşeni daha temiz kopyalar verir (Inworld Voice Isolator); bunlar **Gürültüsüz**'e ilk bastığınızda oluşturulur. Bu
  sürüm bir kurulum güncellemesi gerektiriyor.
  macOS 13'te yalnızca **Daha iyi gürültü giderme** çalışır, çünkü DPDFNet2 macOS 14 gerektirir.
* **Üretilen konuşma yapay zekâ üretimi olarak işaretlenir:** Konuşma, Kitap, Düzenleme ve Tasarım'ın ürettiği her ses
  (API ve MCP üzerinden de) duyulmayan bir filigran (Resemble AI'ın Perth'ü), dosyaları da dışa aktarmalarda ve
  videolarda korunan bir "AI-generated with Mimvox" etiketi taşır.
* **Bol bellek varken eğitim artık bellek yetersizliğinden durdurulmuyor:** Linux'ta kısa bir takılma, örneğin bir
  eğitimin ilerlemesini kaydetmesi, RAM'in çoğu boşken bile belleğin azalması sayılıyordu. Mimvox artık bir modeli
  yalnızca bilgisayar belleği bir de diskten geri okumak zorunda kaldığında durduruyor.
* **OmniVoice, GTX 1650 gibi kartlarda yeni bir sesi kullanabiliyor:** yeni bir referans klibin kontrolü bu kartlarda
  başarısız oluyordu, çünkü Whisper'ın yarı hassasiyetli ağırlıkları bu tür kartlarda geçersiz sonuçlar veriyor. Whisper
  artık tam hassasiyetle yeniden çalışıyor ve oturumun geri kalanında böyle kalıyor.
* **MCP modelleri listeler:** yeni `list_models` aracı, kurulu her ses klonlama modelini dilleri ve kullandığı konuşma
  işaretleriyle birlikte verir. Kitap ve yeniden seslendirme araçları işaretlerin orada da çalıştığını söyler; araçlar
  artık Redub'a uygulamadaki gibi Düzenleme (Edit) diyor.
* **Uygulama dilini değiştirmek her metni bir anda değiştirir:** kayıt kartları yeni dilde yeniden yüklenir, eski hata
  satırları kaybolur ve kurulum adımları adlarını yeni dilde gösterir.
* **Ukraynacada Konuşma'nın model listesine Otomatik geri geldi:** HolosTTS kuruluyken liste HolosTTS'i gösteriyor ama
  Otomatik'i göstermiyordu.
* **Metinler kenarlardan uzak durur:** iki satırlık başlığı olan bir kayıt bölümünün üstünde ve altında boşluk kalır,
  Konuşma'nın Sonuçlar kartındaki dışa aktarma düğmesi de her dilde kartın içinde kalır.

## 0.10.0

* **Uygulama 15 dilde:** üst çubuktaki bayrak düğmesi dili seçer: İngilizce, Ukraynaca, Rusça, Almanca, Fransızca,
  İspanyolca, İtalyanca, Japonca, Basitleştirilmiş Çince, Brezilya Portekizcesi, Korece, Hintçe, Türkçe, Lehçe ve
  Endonezce. İlk açılışta sistemin dili seçilir. Her ekran bu dili izler: kurulum, Ses, Konuşma, Kitap, Düzenleme,
  Tasarım, Ayarlar, oynatıcı, güncellemeler, dosya pencereleri, hata mesajları ve konuşma motorunun kendi mesajları
  (hatalar, kurulum adımları, kayıt notları, okuma düzeyleri ve hazır ayarlar). Tasarım'daki VoxCPM2 açıklamaları
  İngilizce kalır, çünkü onları model okur. API ve MCP istemcileri, `engine.language` ile başka bir dil istemedikçe
  İngilizce alır.
* **Sürüm notları sizin dilinizde:** Güncellemeler penceresi ve güncelleme bildirimi, her sürümün notlarını uygulamanın
  dilinde gösterir.
* **Menü satırı ve mikrofon sorusu çevrildi:** uygulamanın Linux menüsündeki satırı ve macOS'un mikrofon erişimi için
  sorduğu soru, aynı 15 dilde sistemin dilini izler.
* **README 15 dilde,** her biri kendi indirme düğmeleriyle; başlığın altındaki dil çubuğu aralarında geçiş yapar.
* **Her metin en küçük pencereye sığar:** 15 dilin hepsinde 1040×620 boyutunda Düzenleme'nin mod başlıkları bir sonraki
  karta taşmak yerine iki satıra bölünür, Kitap ekranı okuma ve duraklatma düğmelerini görünür tutar (sesler bölümü
  kaydırılır), dil menüsü pencerenin dışına taşmak yerine kaydırılır, dışa aktarma menüsü tüm fotoğraf denetimlerini
  gösterir ve "…" ile kesilen metinler artık alt satıra geçer. Bir test, her ekranı her dilde bu boyutta denetler.
* **Her model için konuşma işaretleri:** bir ses için `[laugh]`, `[sigh]`, `[oh]`, `[ah]` ya da `[hmm]`, cümlenin geri
  kalanını o tarzda okutmak için `[whisper]`, `[shout]`, `[sad]`, `[happy]` ya da `[angry]`, hızı için de `[slow]` ya da
  `[fast]` yazın. Konuşma'daki **İşaretler** düğmesi bunları ekler ve seçili modelin hangi grupları kullanmadığını,
  hangi modelin kullandığını söyler; işaretler metinde vurgulanır ve altındaki bir satır modelin atladığı işaretleri
  listeler. Aynı işaretler Kitap, Düzenleme, API ve MCP'de de çalışır
  ([#213](https://github.com/tarpetos/mimvox/issues/213)).
* **Konuşma'da bir kılavuz:** İşaretler listesindeki **İşaretler nasıl çalışır**, konuşma işaretlerini, kelime vurgusunu
  (vurgulu ünlüden önce `+`) ve OmniVoice fonemlerini her biri için bir örnekle açıklar; kılavuzdaki ok listeye geri
  götürür. Kelime sayısı ve konuşma süresi metin kutusunun altındaki satıra taşındı, **Metin dosyası aç** da bir simgeye
  dönüştü; böylece metnin üstündeki satır her dile sığar.
* **Konuşma, başka dildeki metni fark eder:** metin seçilen dilden başka bir dilde görünüyorsa **Dil** alanının
  altındaki bir satır bunu söyler, **Değiştir** de metnin dilini seçer.
* **Dört sekme:** Ses (Kayıt ve Eğitim "1 Kayıt | 2 Eğitim" anahtarının arkasında, eğitim ilerlemesi sekmenin üzerinde),
  Konuşma, Düzenleme (eski adı Redub), Tasarım; sekmeler her dilde adları kadar geniştir.
* **Video oynatıcı çubuğunda oynar:** görüntüsü her ekranda başlığın yanında küçük bir resim olarak görünür. Bir tıklama
  onu büyük gösterir; orada bir tıklama duraklatır ya da devam ettirir; Esc, yanına bir tıklama ya da başka bir sekme
  onu yerine geri koyar. Çift tıklama (ya da tam ekran düğmesi) yalnızca görüntüyü tüm ekranda gösterir; Esc bundan
  çıkar.
* **Oynatıcı çubuğunda ses düzeyi:** bir kaydırıcı ve sesi kapatma düğmesi; düzey bir sonraki açılış için saklanır.
* **Mesajlar artık düğmeleri örtmüyor:** mesaj artık üst çubuğun altında görünür; önceden birkaç saniye boyunca ekranın
  altındaki Oluştur'u ve diğer düğmeleri örtüyordu.
* **Ses olmadan Düzenleme:** ses eklemenizi isteyen satır, ana düğmenin altına girmek yerine alt satıra geçer.
* **Kitap modu uzun kitaplarda da hızlı kalır:** yalnızca listenin görünen kısmına yakın bölümler oluşturulur ve okunmuş
  bir kitabın bölümleri artık her yeniden çizimde yeniden hash'lenmez. 46 bölümlük bir kitapla Konuşma'nın bir yeniden
  çizimi 1,3-2,1 ms yerine 0,85 ms sürer, işaretçinin üzerinde gezinmesi de kare başına 0,5 yerine 0,35 ms. Geliştirme
  derlemeleri bağımlılıklarını optimize edilmiş olarak derler; bu da onları yaklaşık üç kat hızlandırır.
* **Yoğun bir Mac modelleri durdurmak yerine çalıştırır:** çok sayıda program açıkken macOS, bir model yüklenirken
  onların boştaki belleğini takas alanına taşır ve Mimvox bu yüzden RAM'in %30'u boşken OmniVoice'u durduruyordu; hiçbir
  şey konuşamıyordu. Artık bir model yalnızca Mac takas edilen belleği geri okuduğunda durdurulur, çünkü Mac tam da o
  zaman yavaşlar. Chrome, Telegram ve Cursor açık olan 24 GB'lık bir Mac'te OmniVoice yeniden konuşuyor; 13 GB'ı sürekli
  meşgul tutan bir programın yanında ise hâlâ bir saniye içinde durduruluyor.
