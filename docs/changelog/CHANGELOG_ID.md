# Catatan perubahan

## Unreleased

* **Ukuran yang benar di XFCE:** pada desktop XFCE dengan penskalaan jendela 2x, misalnya di layar 4K, Mimvox tampil
  setengah dari ukuran seharusnya. Kini ia mengikuti setelan itu.
* **Ejaan Amerika:** teks bahasa Inggris di aplikasi, panduan, dan situs web kini hanya memakai bahasa Inggris Amerika.
  Perintah yang memuat lisensi di server kini `mimvox-server license`; ejaan lama tetap berfungsi.
* **Buat lagi satu bagian dari sebuah hasil:** jika satu kalimat kurang baik, tekan **Bagian** pada hasil itu di
  Bicara, centang yang terdengar salah atau ubah teksnya, lalu tekan **Buat lagi**. Hanya itu yang dibuat lagi, dengan
  suara, model, dan pengaturan hasil tersebut. Dengarkan versi baru, pilih yang terbaik, lalu tekan **Simpan sebagai
  hasil baru**; hasil pertama tetap seperti semula. Versi yang belum Anda simpan tetap ada setelah aplikasi dimulai
  ulang. Ini berlaku untuk hasil yang dibuat di komputer Anda mulai versi ini.
* **Normox juga membaca yang Anda ketik saat ia membaca:** dengan **Saat mengetik** aktif, angka yang Anda ketik ketika
  Normox masih membaca teks tetap seperti semula. Kini angka itu juga dibaca.
* **Ucapan tetap tersimpan saat berkasnya tidak bisa dibuat:** di komputer tanpa FFmpeg, sebuah hasil hilang jika harus
  disimpan sebagai MP3 atau format lain dan itu gagal. Kini hasil itu disimpan sebagai WAV.
* **Hasil Bicara yang dihapus program lain langsung hilang dari daftar:** setelah dihapus lewat API atau MCP, kartunya
  masih ada sampai Anda membuka lagi Bicara. Kini kartu itu langsung hilang.
* **Untuk program dan asisten AI:** peristiwa baru `outputs.deleted` menyebutkan hasil yang baru saja dihapus di
  aplikasi atau lewat API agar daftar Anda bisa mengikuti, dan `voices.changed` kini juga datang setelah rekaman atau
  klip referensi sebuah suara berubah. `sha256` yang baru di `outputs.list` dan `tts.done` menunjukkan apakah berkas
  hasil Bicara telah berubah sejak dibuat, dan `takes` di `outputs.list` menunjukkan berapa bagiannya yang memiliki
  versi baru, yang ikut terhapus bersamanya. `tts.generate` menerima `spoken_pieces` di samping `spoken`, yaitu `pieces`
  dari jawaban `text.normox`: bagian-bagian hasil itu lalu menampilkan teks seperti yang ditulis, bukan seperti yang
  diucapkan.
* **Tag “AI-generated” dan mode Komersial:** WAV yang dibuat Mimvox setelah dimulai ulang untuk memutar hasil yang
  disimpan sebagai MP3 atau format lain bisa saja tidak membawa tag itu dan kini selalu membawanya, dan mode Komersial
  menanyakan asal sebuah suara ketika daftar rekamannya tidak bisa dibaca, alih-alih menganggap rekaman itu milik Anda
  sendiri.

## 0.15.0

* **Cloud Mimvox:** kartu grafis sewaan kini bisa membuat teks panjang, buku, sulih suara, atau pelatihan suara untuk
  Anda, sementara komputer Anda sendiri tetap bebas. Pilih **Cloud** di **Tempat membuatnya**, di samping **Buat** atau
  di baris yang menunggu dalam **Antrean**. Sebelum mengirim apa pun, Anda melihat harganya dalam kredit dan perkiraan
  waktunya, untuk paling banyak tiga kecepatan. Cloud berfungsi dalam mode Komersial, dengan lisensi dari [situs web
  kami](https://hevlich.com/mimvox/commercial) dan kredit prabayar, untuk teks 2.000 karakter atau lebih dan sulih suara
  satu menit atau lebih. Setiap lisensi mendapat 300 kredit gratis untuk mencoba cloud. Versi Mac App Store tidak
  memilikinya.
* **Anda yang menentukan apa yang dikirim ke cloud:** semuanya dibuat di komputer Anda sendiri kecuali Anda mengirim
  tugas ke cloud. Saat itu teks, berkas, atau rekaman tugas tersebut beserta suaranya dikirim ke server yang disewa
  Mimvox. Semua itu dihapus di sana saat tugas selesai, dan hasilnya dihapus setelah komputer Anda menerimanya, atau
  setelah satu hari. Semuanya dijelaskan di [halaman privasi](https://hevlich.com/mimvox/privacy). Kredit Anda hanya
  ditahan sampai pekerjaan dimulai, dan kembali jika tidak ada kartu grafis yang bebas tepat waktu.
* **Sulih suara dari cloud belum memiliki musik latar:** untuk mempertahankan musiknya, buat sulih suara di komputer
  Anda sendiri. Di cloud, sulih suara tidak memerlukan model suara maupun modul **Terjemahan** di komputer Anda, dan
  untuk sulih suara ke bahasa Ukraina **Otomatis** memakai dots.tts.
* **Anda melihat sampai di mana tugas yang dikirim ke cloud:** sampai hasilnya ada, tugas itu menjadi baris pertama di
  **Hasil** pada **Bicara** dan **Sunting**, dan untuk buku berada di atas **Buku Anda**. Baris itu menunjukkan
  statusnya, kredit yang ditahan untuknya, dan kemajuannya. Selama teks atau file yang sama sedang dalam perjalanan,
  tombolnya bertuliskan **Kirim lagi**, karena akan dibuat dan dibayar dua kali.
* **ZONOS3-Small, model suara untuk kartu grafis yang sangat besar:** menurut pembuatnya, model ini berbicara dalam
  semua 70 bahasa, dan berfungsi dalam mode Komersial. Model ini memerlukan Linux dan kartu grafis sekelas NVIDIA H100,
  jadi kebanyakan komputer tidak bisa menjalankannya, tetapi cloud bisa. Di komputer yang tidak bisa menjalankannya,
  model ini tampil abu-abu di daftar. Letaknya paling akhir di daftar **Model**, dengan tanda **Sangat berat**, dan
  **Otomatis** tidak memilihnya di komputer Anda. Pilihan **Model** kini juga tampil saat hanya satu model yang
  terpasang.
* **Tidak ada jendela kesalahan saat Mimvox ditutup lebih awal:** jika Anda menutupnya ketika ia masih mengukur ukuran
  bagian-bagiannya, Windows dapat menampilkan kesalahan `uv.exe`. Kini tidak lagi.
* **Napas dots.tts lebih pelan:** model ini sering menarik napas dengan keras di antara dua frasa. Kini Mimvox
  mengecilkan napas seperti itu; napas yang pelan masih bisa terdengar.
* **dots.tts membaca sampai akhir dalam bahasa Ukraina dan Finlandia:** sebelumnya kata-kata terakhir dari bagian yang
  lebih panjang sering terlewat. Kini Mimvox memberinya bagian yang lebih pendek dalam kedua bahasa ini.
* **Peringatan bahasa berfungsi dalam mode Komersial:** **Bicara** tidak memberi tahu bahwa teks berbahasa lain dari
  yang dipilih jika tidak ada model suara terinstal yang boleh membaca bahasa itu secara komersial. Kini peringatan itu
  muncul di setiap mode. Buku dalam bahasa seperti itu juga dikenali.
* **Setiap kalimat sama kerasnya:** beberapa model membaca satu kalimat jauh lebih pelan daripada yang lain, atau
  suaranya perlahan menghilang di kalimat panjang. Bicara dan Buku kini menyamakan kenyaringan semua ucapan dengan
  model apa pun. Hanya kalimat dengan tanda seru yang sedikit lebih keras, `[shout]` tetap keras dan `[whisper]` tetap
  pelan.
* **Lebih sedikit kata yang hilang:** model suara kadang berhenti jauh sebelum akhir teks, sehingga beberapa kalimat
  hilang dari sulih suara. Mimvox kini mengetahuinya dan membuat ulang bagian itu, bila perlu kalimat demi kalimat. Jika
  ucapan tetap terlalu pendek untuk teksnya, sebuah pesan dan entri di antrean menyebutkan tempatnya, untuk hasil dari
  komputer ini maupun cloud. Pada buku, bagian seperti itu juga dibuat ulang, tetapi tidak ada pesan yang menyebutkan
  tempatnya. OmniVoice tidak diperiksa.
* **Suara dari rekaman di bawah sepuluh detik langsung bisa berbicara:** Mimvox menyebut suara seperti itu siap, tetapi
  kemudian mengatakan bahwa suara itu belum punya rekaman. Kini tiga detik ucapan sudah cukup. Suara yang sudah Anda
  buat dengan cara ini berfungsi setelah Anda memilihnya dan membuka **Kelola suara**.
* **Sulih suara tanpa jeda kosong yang panjang dan sama kerasnya:** saat suara berbicara lebih cepat daripada aslinya,
  kadang ada hening beberapa detik setelah bagian yang berisi beberapa kalimat. Waktu itu kini dibagi ke jeda
  antarkalimat, sehingga kalimat dimulai lebih dekat dengan aslinya. Semua bagian juga sama kerasnya, dan `[whisper]`
  tetap pelan.
* **Peringatan sebelum ZONOS3-Mini membaca teks sampai tidak dapat dipahami:** ini bisa terjadi jika bahasa suara
  berbeda dari bahasa teks, misalnya suara Inggris dengan teks Ukraina. **Bicara** dan **Sunting** kini memberi tahu dan
  menyarankan klip referensi dalam bahasa teks atau model lain.
* **Pemasangan baru memakan lebih sedikit ruang:** di antara model kloning suara, kini hanya OmniVoice yang dicentang di
  awal; centang yang lain di tempat yang sama atau pasang nanti. Yang sudah terpasang tetap ada. Di daftar itu,
  OmniVoice dan “Ucapan bahasa Ukraina” kini menyebutkan bahwa keduanya khusus penggunaan nonkomersial. Jika hanya cloud
  yang akan membuat ucapan Anda, centang **Tanpa model suara dulu**.
* **Chatterbox berhenti setelah kata terakhir:** setelah sebuah kalimat, model ini sering berlanjut hingga tiga detik
  dengan derau atau kata-kata karangan. Kini Mimvox memotong ucapan pada jeda setelah kata terakhir, dan membuat ulang
  kalimat itu jika tidak ada jeda.
* **ZONOS3-Mini terdengar tidak terlalu teredam:** satu kalimat bisa terdengar jernih dan kalimat berikutnya teredam.
  Kalimat-kalimat kini terdengar jauh lebih seragam, terutama bila rekaman suaranya dalam bahasa teks. Suara yang
  membaca bahasa lain, seperti pada kebanyakan sulih suara, masih bisa sedikit berubah pada nada tertinggi.
* **Suara dari berkas tidak lagi diminta membaca teks:** jika sebuah berkas berisi kurang dari sepuluh detik ucapan,
  Mimvox menyarankan membaca seluruh teks untuk hasil terbaik. Kini saran itu hanya muncul untuk rekaman di aplikasi.
* **Membuka setup tidak lagi membuat Windows memasang Python:** di komputer yang memiliki pengelola instalasi Python
  tetapi tanpa Python, Windows memasangnya begitu setup dibuka. Mimvox tidak memerlukannya: ia membawa Python sendiri.
* **Sulih suara mengikuti bahasa yang diucapkannya:** saat di **Sunting** masih ada transkrip dalam bahasa lain, bahasa
  itulah yang menentukan model suara mana yang berbicara dan apakah Normox membaca angkanya. Kini yang menentukan adalah
  bahasa tujuan sulih suara.
* **Tidak ada lagi galat palsu tentang OmniVoice dalam mode Komersial:** OmniVoice tidak dipakai dalam mode Komersial,
  dan aplikasi menampilkannya di sana sebagai gagal atau hilang. Kini tidak lagi.
* **Berkas lisensi punya ikon sendiri:** berkas `.mvxlic` kini tampil sebagai halaman dengan ikon Mimvox dan segel emas.
  Klik dua kali membukanya di Mimvox, seperti sebelumnya.
* **Antrean yang lebih ringkas:** setiap baris menampilkan satu baris teksnya, dan menekan teks itu menampilkan
  semuanya. Tugas yang selesai dikelompokkan menurut hari selesainya, yang terbaru lebih dulu.
* **Tombol tetap di tempatnya:** **Putar otomatis** tetap sama lebarnya saat Anda mengubahnya. Di **Bicara**, **Buku**,
  dan **Sunting**, tombol berada di samping teksnya dan pindah ke bawahnya hanya di jendela kecil.
* **Untuk program dan asisten AI:** `book.take` memasukkan berkas bab yang sudah jadi ke dalam buku, dan `book.settings`
  menerima `skip`, yaitu bab yang dilewati. `hello` mencantumkan model suara yang tidak terpasang dan mengatakan apakah
  komputer ini bisa menjalankannya. Galat `not_ready` menyebut bagian yang hilang, misalnya `whisper_missing`.

## 0.14.1

* **Kalimat yang Anda ketik di transkrip tetap ada di subtitel:** kalimat baru yang ditambahkan ke sebuah baris di
  **Sunting** sering hilang dari subtitel yang disimpan dan dari video bersubtitel. Kini kalimat itu tampil di dekat
  barisnya, dan yang benar-benar diucapkan tetap di tempatnya.
* **Hasil yang diubah di program lain diputar sebagaimana adanya sekarang:** setelah Anda mengedit atau mengganti
  berkas sebuah hasil, suara lama masih diputar sampai Mimvox dimulai ulang. Kini berkas yang baru yang diputar.
* **Untuk program dan asisten AI:** `outputs.play` memutar bab yang salah ketika dua buku memiliki berkas bab dengan
  nama yang sama, dan `text.import` memberi waktu baca yang jauh terlalu singkat untuk satu buku penuh berbahasa
  Mandarin atau Jepang. Kini keduanya benar.
* **Suara baru dari API dan MCP langsung muncul:** suara yang dibuat, diganti namanya, atau dihapus oleh program lain
  baru berubah di menu suara setelah Anda membuka suara Anda. Kini menu itu langsung mengikuti.
* **Antrean menunggu lisensi komersial Anda:** ketika lisensi dipindahkan, berakhir, atau tidak bisa dikonfirmasi, sisa
  antrean dibuat hanya untuk penggunaan pribadi. Sekarang yang Anda tambahkan dalam mode Komersial menunggu, menampilkan
  alasannya di barisnya, dan dibuat sendiri begitu mode Komersial aktif lagi; yang lain tetap berjalan. Tugas dari API
  dan asisten AI juga begitu.
* **Normox mengubah teks yang diketik lagi:** dengan **Saat mengetik** pada **Ganti**, angka dalam teks yang Anda hapus
  lalu ketik sekali lagi tetap seperti semula. Kini angka itu diganti lagi.
* **Perbaiki di Pengaturan > Modul:** saat ada yang tidak berfungsi, satu tombol menyusun ulang mesin suara dan modul
  yang terpasang serta hanya mengunduh yang rusak atau hilang. Suara, buku, hasil, dan pengaturan Anda tetap seperti
  semula, dan mesin lama baru diganti setelah yang baru berfungsi.
* **Penyiapan merapikan sisanya sendiri:** setelah pembaruan, paket unduhan yang hanya bisa dipakai versi Mimvox
  sebelumnya dihapus. Paket itu memakan hingga beberapa GB di folder data.
* **Normox membaca satuan bahasa Inggris di akhir kalimat dengan benar:** “The film runs 90 min. Then came 3 guests.”
  dulu dibaca dengan “ninety minute”, kini “ninety minutes”. Begitu juga km, kg, dan satuan lain. Setelah pembaruan ini
  aplikasi meminta penyiapan dijalankan sekali: penyiapan kini memasang Normox.

## 0.14.0

* **Tidak ada lagi "RAM kosong tidak cukup" palsu di Linux:** model dihentikan saat dimuat ketika program lain menunggu
  memori, meski memori kosong masih banyak. Kini Mimvox menghentikan model hanya ketika Mimvox sendiri menunggu memori.
* **VoxCPM2 butuh separuh RAM untuk dimuat:** di Windows model ini sesaat memakai sekitar 16 GB dan berhenti karena
  kekurangan memori ketika program lain memakai banyak memori. Kini model ini memakai sekitar 8 GB.
* **Qwen3-TTS, satu model suara lagi:** model ini mengkloning suara Anda dalam sepuluh bahasa (Jerman, Inggris, Spanyol,
  Prancis, Italia, Jepang, Korea, Portugis, Rusia, dan Mandarin), dan di Desain membuat suara baru dari kata-kata Anda
  sendiri. Jika dots.tts juga terpasang, suara-suara itu berbicara dalam semua 70 bahasa. Model ini berfungsi dalam
  mode komersial. Pasang di **Pengaturan** > **Modul**.
* **Lebih sedikit bagian di Pengaturan:** **Periksa file** kini ada di **Lisensi komersial**, dan folder data ada di
  **Umum**.
* **Gaya hanya menampilkan yang berfungsi:** Ekspresi dan Kualitas tidak lagi muncul untuk model suara yang tidak
  memakainya.
* **Hasil bisa menunggu Putar:** matikan **Putar hasil begitu dibuat** di **Pengaturan** > **Umum**, maka Bicara dan
  Desain membuat hasil tanpa suara; hasilnya menunggu sampai Anda menekan Putar.
* **Desain membaca hingga 30 detik:** pada teks yang lebih panjang suaranya berubah dan model menambahkan bunyi sendiri.
  Kini Desain meminta teks yang lebih pendek; Bicara membaca teks panjang dengan suara yang Anda simpan.
* **Desain dengan dots.tts membaca hingga 12 detik:** pada teks yang lebih panjang dots.tts sering berhenti sebelum
  akhir. Jika bahasanya dibaca dots.tts, Desain kini meminta teks hingga 12 detik ucapan.
* **Linux di ARM64:** AppImage dan .deb untuk komputer ARM 64-bit, seperti papan ARM dan server. Di sana Mimvox berjalan
  di prosesor; dengan kartu NVIDIA, penyiapan memasang build CUDA PyTorch untuk ARM, yang sudah diuji di NVIDIA GB10:
  ucapan, terjemahan, dan pelatihan suara.
* **RX 6700, 6600, dan 6500 di Linux:** kartu-kartu ini kini menjalankan model di kartu grafis; build PyTorch untuk
  Linux hanya berisi kode untuk chip RX 6800 dan 6900, yang juga bisa dijalankan kartu RX 6000 lainnya. Belum diuji pada
  kartu seperti itu.
* **Kartu AMD di samping prosesor dengan grafis AMD:** model suara bisa berjalan di chip grafis di dalam prosesor lalu
  langsung berhenti. Kini model hanya memakai kartu yang ditemukan saat penyiapan.
* **Subtitle di video yang dibuat di Docker:** image Docker kekurangan font dan sebuah pustaka sistem, sehingga video
  yang disulihsuarakan keluar tanpa subtitle di gambarnya, dan ekspor video dengan subtitle gagal. Kini keduanya
  berfungsi.
* **Tanda tekanan dalam teks Ukraina dan Rusia untuk ZONOS3-Mini:** tanda tekanan (+ sebelum vokal yang ditekan atau
  tanda akut) sampai ke ZONOS3-Mini sebagai huruf kapital, yang sering diabaikannya. Kini tanda itu sampai sebagai tanda
  akut setelah vokal, dan ZONOS3-Mini lebih sering mengikutinya.
* **Pemutaran berlanjut setelah perangkat suara berganti:** jika keluaran suara hilang saat trek dijeda (komputer tidur,
  headphone dicabut), tombol Putar dan Spasi di bilah pemutar tidak melakukan apa-apa. Kini pemutar membuka keluaran
  lagi dan melanjutkan dari titik yang sama.
* **Spasi yang ditahan dihitung sekali:** menahan Spasi memulai dan menghentikan perekaman berulang kali, sehingga
  perekaman bisa mati saat Anda membaca, dan pemutar terus berganti antara putar dan jeda.
* **Tanpa derau sesuai dengan rekamannya:** jika suatu bagian direkam ulang saat rekaman sebelumnya masih diperiksa,
  **Tanpa derau** bisa memutar rekaman yang salah.
* **Komersial kini satu sakelar:** letaknya di bilah atas jendela dan berwarna biru selama mode komersial aktif. Tab
  berada di tengah jendela dan hanya menampilkan ikonnya saat jendela sempit.
* **Bahasa ada di Pengaturan:** pilih bahasa aplikasi di **Pengaturan** > **Umum**. Di bilah atas, pengaturan dan
  suara kini berbagi satu tombol.
* **Layar penuh:** F11 menampilkan Mimvox di seluruh layar, dan F11 sekali lagi untuk kembali. Di Mac tombolnya
  Control+Command+F.
* **Komputer tetap menyala selama ucapan dibuat, buku dibaca, atau suara dilatih:** pekerjaan tidak lagi terputus oleh
  mode tidur; layar tetap bisa mati. Sakelar di Pengaturan mematikannya.
* **Putar otomatis di samping Buat:** sakelar **Putar hasil begitu dibuat** dari Pengaturan kini juga ada di samping
  Buat di Bicara, sebagai **Putar otomatis: aktif / nonaktif**. Aktifkan saat ucapan sedang dibuat, dan ucapan itu
  diputar dari awal, setelah yang sedang diputar selesai. Jika aktif, pengatur volume kini muncul sebelum kata-kata
  pertama diputar.
* **Geser posisi saat ucapan masih dibuat:** bilah pemutar kini punya kenop juga selama teks dibuat. Klik atau seret di
  dalam bagian yang sudah jadi untuk mendengarnya lagi atau melompat maju; sebelumnya ini baru bisa setelah seluruh teks
  siap.
* **Antrean di Bicara:** Buat kini menambahkan teks Anda ke antrean, juga saat teks lain sedang dibuat. Mimvox membuat
  teks satu per satu. Antrean tetap ada setelah aplikasi dimulai ulang, dan teks yang gagal tidak menghentikan yang
  lain. Tab Antrean yang baru menampilkan teks yang sedang dibuat, yang menunggu, dan yang selesai; yang selesai tetap
  ada di daftar setelah aplikasi dimulai ulang. Di sana Anda dapat menjeda antrean, menghapus teks yang menunggu, dan
  mencoba lagi teks yang gagal atau dihentikan. Pemutar mengikuti antrean seperti daftar putar, dan antrean tidak pernah
  memotong teksnya sendiri yang sedang diputar; di tab Antrean Anda dapat memutar teks mana pun yang sudah memiliki
  suara. Setelah pemutar dijeda atau ditutup, tidak ada yang mulai sendiri sampai Anda menekan putar, mengaktifkan putar
  otomatis saat pemutar tertutup, atau menambahkan atau mencoba lagi teks saat tidak ada teks lain yang menunggu atau
  sedang dibuat.
* **Ubah teks yang sudah ada di antrean:** setiap baris di tab Antrean menyebutkan model suaranya, dan teks yang
  menunggu, gagal, atau dihentikan dapat diberi model lain di sana. **Buat berikutnya** menempatkan teks yang menunggu
  di urutan pertama, klik pada teks menampilkan seluruh isinya, dan **Buka di Bicara** membawanya kembali ke Bicara
  beserta pengaturannya.
* **Lebih banyak pilihan untuk teks yang selesai dan gagal di antrean:** **Buat lagi dengan…** membuat ulang teks yang
  selesai dengan model pilihan Anda, dan baris yang selesai memiliki **Ekspor ke…** dan **Tampilkan di folder**. **Coba
  lagi yang gagal** memasukkan semua teks yang gagal ke antrean lagi sekaligus.
* **Berapa yang tersisa di antrean:** tab Antrean menampilkan berapa teks yang menunggu dan, begitu Mimvox mengetahui
  kecepatan modelnya di komputer Anda, kira-kira berapa lama pembuatannya.
* **Model yang tidak muat di memori tidak menghentikan teks lain:** teks itu gagal dengan alasannya, dan teks berikutnya
  dimulai. Jika semua teks lain yang menunggu memerlukan model yang sama, antrean dijeda dan menyebutkan alasannya,
  sehingga teks-teks itu tidak gagal satu per satu. Antrean berlanjut saat Anda menekan **Lanjutkan**, menghapus teks
  itu, atau memberinya model lain.
* **Buku di antrean:** buku yang dibacakan di komputer Anda kini juga ada di antrean. Saat hal lain sedang dibuat,
  tombol pada buku menjadi **Tambah ke antrean**, dan buku dibacakan saat gilirannya tiba, dengan bab, suara, dan
  pengaturan saat Anda menambahkannya. Tab Antrean menampilkan bab dan sisa waktu setiap buku; di sana Anda dapat
  menjeda, melanjutkan, membatalkan, atau membukanya. Buku yang dijeda memberi jalan bagi item berikutnya.
* **Pekerjaan Sunting dan pelatihan suara di antrean:** setiap pekerjaan di Sunting kini bisa menunggu gilirannya: sulih
  suara, konversi suara, pengucapan ulang, subtitel, transkripsi, pemisahan menjadi trek, dan ekspor dari Studio. Saat
  hal lain sedang dibuat, tombolnya menjadi **Tambah ke antrean**, dan Anda bisa langsung membuka file berikutnya. Saat
  transkrip atau terjemahan siap ditinjau, barisnya di tab Antrean membukanya di Sunting. Pelatihan suara juga bisa
  menunggu di antrean, satu suara demi satu, serta dijeda dan dilanjutkan dari barisnya. Suara baru di Desain, pencarian
  penutur dalam buku, suara baru untuk peran-perannya, dan bab yang dibacakan ulang kini juga menunggu di antrean.
  Pekerjaan yang terputus karena aplikasi ditutup tidak dimulai lagi dengan sendirinya: pekerjaan itu menunggu di
  antrean sampai Anda menekan **Coba lagi**.
* **Suara dari Desain tidak lagi terdengar teredam:** pada 39 bahasa yang dibaca dots.tts, suara yang didesain ikut
  terdengar teredam, "seperti di dalam pipa", seperti rekaman penutur asli yang menjadi sumber pelafalannya. 48 rekaman
  itu diganti dengan rekaman yang jernih.
* **Kalimat utuh dalam bahasa Jepang, Korea, dan Tionghoa dengan ZONOS3-Mini:** dengan suara yang berbicara lambat,
  ZONOS3-Mini berhenti di tengah kalimat. Kini ZONOS3-Mini memberi lebih banyak waktu untuk setiap karakter
  bahasa-bahasa ini.
* **Teks panjang dalam bahasa Jepang, Korea, dan Tionghoa sampai selesai dengan dots.tts:** dengan suara yang berbicara
  lambat, dots.tts berhenti sebelum akhir teks yang panjang. Kini dots.tts memberi lebih banyak waktu untuk setiap
  karakter bahasa-bahasa ini.
* **Jumlah dalam teks bahasa Inggris:** 1,250 dollars dibaca seperti tahun ("twelve fifty dollars"). Angka dengan koma
  ribuan, atau yang diikuti mata uang atau satuan, kini dibaca sebagai jumlah; tahun tetap dibaca sebagai tahun.
* **Buat klip berhasil sejak percobaan pertama dan bisa dibatalkan:** model yang membacakan kalimat penutur asli tetap
  berada di kartu grafis saat dots.tts dimuat, sehingga percobaan pertama sering kehabisan memori; kini model itu
  melepas kartu lebih dulu. **Batal** menghentikan klip yang sedang dibuat, dan setelah klip jadi, Bicara menyebut suara
  itu dibuat, bukan direkam.
* **Suara hasil desain tanpa aksennya di bahasa lain:** suara yang dibuat di Desain membawa aksen bahasa asalnya ke
  semua bahasa lain, dan Bicara menawarkan merekam klip dalam bahasa itu, padahal tak seorang pun bisa melakukannya
  untuk suara seperti itu. Bicara dan **Tambah bahasa** pada suara kini menawarkan **Buat klip**: dots.tts membacakan
  klip pendek dalam bahasa itu dengan suara yang sama dan pelafalan penutur asli, dan ucapan dalam bahasa itu memakainya
  sejak saat itu.
* **Seri GTX 10:** kartu seperti GTX 1060, 1070, dan 1080 kini menjalankan model di kartu grafis. Penyiapan memasang
  build PyTorch untuk CUDA 12.6 bagi kartu ini, build terbaru yang masih punya kode untuk kartu tersebut, dan Mimvox
  yang terpasang meminta penyiapan dijalankan lagi di kartu seperti itu. Sudah diuji di GTX 1080 di Linux: ucapan,
  terjemahan, dan pelatihan suara.
* **Studio, mode baru di Sunting:** mode ini memisahkan rekaman menjadi trek: satu untuk tiap pembicara, satu untuk
  musik, dan satu untuk suara lainnya. Anda bisa membisukan atau menghapus trek, memotong bagiannya, mengurungkan
  langkah, menaruh audio sendiri di trek, dan menggesernya di garis waktu. Anda juga bisa memberi trek atau bagiannya
  suara lain dengan kata-kata dan waktu yang sama, memutar satu trek atau satu bagian saja, dan mengulangi langkah yang
  diurungkan. Suara barunya bisa salah satu suara Anda atau berasal dari file audio atau video. Seret di atas skala
  waktu untuk memutar atau menghapus bagian dari semua trek sekaligus. Audio tambahan dan suara yang diganti tercantum
  di bawah treknya, tempat Anda bisa mengganti atau menghapusnya. Campurannya bisa diputar dari posisi mana pun dan
  diekspor sebagai audio atau, untuk video, dengan gambar aslinya. Nyanyian tetap bersama musik. Instal **Ucapan, musik,
  dan efek** di **Pengaturan** > **Modul**.
* **Proyek di Sunting:** setiap file yang Anda buka tetap ada di daftar baru **Proyek** beserta pekerjaan Anda: teks,
  foto, trek, dan mode. Buka file lain dan kembali kapan saja.
* **Ruang lebih luas:** arahkan penunjuk ke tepi kanan jendela, lalu tombol di sana menyembunyikan atau menampilkan lagi
  panel samping. Bagian atas Sunting lebih ringkas.
* **File dari Sunting punya nama baru:** hasil baru disimpan sebagai `edit_<tanggal>_<waktu>`, bukan
  `redub_<tanggal>_<waktu>`. Hasil sebelumnya tetap memakai namanya dan tetap ada di daftar hasil.
* **Normox menulis angka sebagai kata:** Bicara memiliki panel **Normox** untuk angka, tanggal, satuan, dan singkatan.
  **Ganti** menulisnya sebagai kata dalam bentuk yang sesuai kalimat. **Sorot** membiarkan teks seperti semula, dan
  suara mengucapkan katanya. Ini berlaku untuk seluruh teks, untuk bagian yang dipilih, atau otomatis saat Anda
  mengetik. Klik tempat yang diubah untuk memilih bacaan lain atau mengembalikannya; urungkan juga berfungsi. Buku dan
  Sunting memiliki sakelar **Normox**. Fitur ini bekerja dalam semua 70 bahasa dan nonaktif sampai Anda menggunakannya.
  Pemakaian pertama mengunduh modelnya (27 MB), dan Mimvox menjaganya tetap terbaru.
* **Pilih cara membaca angka yang belum pasti dalam buku:** saat **Normox** aktif, Buku menampilkan bagian yang belum
  pasti bagi Normox. Pilih bacaan lain atau ketik sendiri sebelum buku dibacakan. Teks buku tetap memakai angka.
* **Suara pria atau wanita dipilih saat membuat:** di Buku, **Buat** di samping sebuah peran kini menanyakan
  **Otomatis**, **Pria**, atau **Wanita**; pilihan di depan suara sudah tidak ada. Suara wanita untuk pria, atau suara
  pria untuk wanita, menampilkan peringatan.
* **Komputer lain dapat membantu:** Mimvox di komputer lain, atau kartu grafis kedua di komputer ini, dapat membuat
  ucapan untuk komputer ini, sehingga buku, sulih suara, atau teks panjang dikerjakan di beberapa sekaligus. Di komputer
  lain itu, tekan **Beralih ke mode pembantu** di **Pengaturan** > **Komputer pembantu**, lalu tempel alamat yang
  ditampilkannya di tempat yang sama di sini. Teks dan klip suara dikirim ke sana melalui koneksi terenkripsi. Dengan
  modul **Pelatihan suara**, komputer itu juga memberi ucapan bunyi suara terlatih; suara itu lalu ikut dikirim ke sana,
  tanpa rekamannya, kecuali Anda mematikannya. Jika komputer itu hilang, pekerjaan berlanjut di sini. Kedua komputer
  memberi tahu jika firewall mungkin menghalangi. Dari sebagian besar jaringan lain, kodenya saja cukup. Untuk memakai
  komputer lain, komputer ini memerlukan lisensi komersial: satu cukup untuk berapa pun jumlahnya, dan komputer yang
  membantu tidak memerlukannya. Kartu grafis kedua tidak memerlukan lisensi.
* **Bantuan dari komputer tanpa layar:** `mimvox-server receive` melakukan hal yang sama di server, begitu pula image
  Docker.
* **Model yang tidak berjalan tidak lagi disebut belum terpasang:** saat OmniVoice sudah terpasang tetapi gagal dimuat,
  Mimvox mengatakan model itu belum terpasang. Kini Mimvox mengatakan bahwa model tidak berjalan.
* **Suara berlanjut setelah Jeda atau Batal yang terlalu awal:** **Jeda** atau **Batal** pada detik-detik pertama
  pencarian siapa yang berbicara dalam buku membuat suara tetap dijeda sampai Mimvox dimulai ulang, dan teks dalam
  antrean menunggu. Kini model suara dimuat kembali.
* **Cari penutur tidak lagi mengganggu pelatihan suara:** menekan **Cari penutur** di Buku saat suara dilatih memuat
  modelnya, lalu model suara, ke kartu grafis di samping pelatihan, sehingga pelatihan bisa kehabisan memori. Kini Buku
  memberi tahu bahwa ucapan dijeda selama suara dilatih, dan meminta Anda mencoba lagi selama model suara masih dimuat;
  penutur yang sudah ditemukan tetap tersimpan.
* **Membatalkan tepat setelah mulai kini benar-benar menghentikan pelatihan:** saat **Batal** ditekan sesaat setelah
  **Mulai pelatihan**, tab **Latih** menampilkan pelatihan sebagai berhenti, padahal pelatihan terus berjalan tanpa
  terlihat: kartu grafis tetap sibuk dan antrean menunggu. Kini pelatihan berhenti.
* **Suara berlanjut setelah Jeda atau Batal tepat sesudah pencarian:** **Jeda** atau **Batal** tepat setelah Mimvox
  menemukan siapa yang berbicara dalam buku, saat model suara dimuat kembali, membuat suara berhenti sampai Mimvox
  dimulai ulang. Kini model selesai dimuat, dan Jeda serta Batal langsung berlaku.
* **Buku yang dibatalkan dihitung ulang:** setelah **Batal**, audio bab yang belum selesai dan sudah dihapus masih ikut
  dihitung saat buku dibaca lagi, sehingga durasi dan sisa waktunya tampil terlalu lama. Kini hanya audio yang ada yang
  dihitung.
* **Bab yang dibacakan belakangan tetap sesuai urutan buku:** jika buku dimulai dengan beberapa bab tidak dicentang lalu
  bab itu dibacakan kemudian, urutan bab di M4B bisa salah, dan bab yang belakangan bisa menggantikan berkas bab lain
  dengan judul yang sama. Berkas bab kini memakai nomornya di buku sejak awal: buku berisi bab 3 dan 5 memiliki berkas
  03 dan 05. Buku lama mendapat urutan yang benar saat Anda melanjutkannya atau membacakan lagi salah satu babnya, jika
  daftar babnya masih seperti semula. Nama berkasnya tidak berubah. Jika Anda menghapus bab dari daftar, atau jika dua
  bab memiliki teks yang sama, bab yang dibacakan kemudian masih bisa berada di tempat yang salah, tetapi tidak ada
  berkas bab yang tergantikan. Jika sebuah bab di buku lama memutar teks bab lain, tekan ↻ di sebelahnya untuk
  membacakannya lagi.
* **Kembali ke kartu grafis:** model suara yang sekali saja tidak mendapat tempat di kartu grafis tetap berjalan di
  prosesor, berkali-kali lebih lambat, sampai Mimvox dimulai ulang. Kini model itu kembali ke kartu pada teks, buku,
  atau sulih suara berikutnya begitu ada tempat, juga di tengah pekerjaan yang panjang.
* **Di Linux model tidak lagi dihentikan selama memori masih tersedia:** membaca ulang berkas model dari disk dianggap
  sebagai kekurangan memori, dan Mimvox menghentikan modelnya sendiri. Kini Mimvox menghentikan model hanya ketika
  memori hampir habis.
* **Suara atau file yang sedang disiapkan tidak lagi mengganggu pelatihan:** **Mulai pelatihan** saat Mimvox menampilkan
  "Menyiapkan suara…", atau tepat setelah file dibuka di **Sunting**, memuat kembali model di kartu grafis yang dipakai
  pelatihan, sehingga memorinya bisa habis. Kini penyiapan berhenti; suara disiapkan lagi setelah pelatihan, dan file
  saat Anda memulai pengeditannya.
* **Suara bahasa Ukraina saat kartu grafis penuh:** ketika memori kosong di kartu tinggal sedikit, HolosTTS bisa
  berhenti dengan galat. Kini HolosTTS beralih ke prosesor: lebih lambat, tetapi suaranya tetap dibuat.
* **Tombol tekanan:** di Bicara, dalam mode Teks, untuk bahasa Ukraina, Rusia, dan Belarus, letakkan kursor sebelum
  sebuah vokal: tombol baru **а́** atau **Ctrl+'** (**Cmd+'** di macOS) memberinya tanda aksen sungguhan atau
  menghapusnya. Petunjuk tekanan kini juga muncul untuk bahasa Belarus, dan satu baris di bawahnya serta di **Cara
  menulis teks** menyebutkan pintasan ini.
* **Hanya M4B sebuah buku:** jika semua bab buku sudah dibacakan tetapi M4B-nya tidak dibuat, karena gagal, dibatalkan,
  atau ffmpeg tidak ada, **Bacakan buku** tetap nonaktif. Kini tombol itu hanya membuat M4B, dan tidak ada bab yang
  dibacakan lagi.
* **Buku memberi tahu apa yang ditunggu M4B:** M4B dibuat setelah semua bab buku dibacakan. Kini Buku menyebutkan bab
  yang masih kurang, berapa bab tanpa centang yang juga dibacakan, dan memberi tahu jika ffmpeg di komputer ini tidak
  bisa membuat M4B.
* **Buku yang terbuka diminta lagi:** jika mesin tidak bisa memberikan buku yang terbuka, bab-babnya tampak belum
  dibacakan sampai Mimvox dimulai ulang. Kini Mimvox memintanya lagi dengan sendirinya.
* **Model dari mesin di luar folder data ditemukan:** jika mesin suara dipasang di folder lain, model yang ada di sana
  tampak belum terpasang. Kini Mimvox menemukan dan memakainya.
* **Pembatalan buku menunggu bab:** jika Anda membatalkan buku atau menghapusnya dari daftar tepat saat sebuah bab
  disiapkan untuk dibacakan ulang, yang satu bisa membatalkan yang lain. Kini Mimvox hanya menunggu persiapan itu
  selesai; babnya tidak dibacakan dulu.
* **Nama suara yang panjang tampil utuh:** dalam pertanyaan suara siapa di file Anda, nama suara yang panjang terpotong.
  Kini nama itu berlanjut di baris berikutnya.
* **M4B yang terhenti tidak merusak yang berikutnya:** jika Mimvox ditutup atau **Batal** ditekan saat M4B sebuah buku
  dibuat, membuatnya lagi bisa menghasilkan file rusak yang disebut siap, atau tidak ada file sama sekali. Kini setiap
  percobaan menulis filenya sendiri, dan Mimvox mengatakan ffmpeg dengan AAC tidak ada hanya jika memang tidak ada.
* **Asisten AI bisa lebih banyak:** asisten yang terhubung lewat MCP bisa memberi trek di Studio atau bagiannya suara
  lain, membuat klip dalam bahasa lain untuk suara hasil desain, menulis angka dalam teks sebagai kata dengan Normox,
  dan memilih cara membaca angka yang belum pasti dalam buku. Untuk program: `/v1/audio/speech` menerima `normox`.
* **Program lain dan asisten AI juga memakai antrean:** pekerjaan yang dikirim program lain atau asisten AI kini
  menunggu di antrean yang sama dengan milik Anda, tidak lagi ditolak karena Mimvox sedang sibuk. Pekerjaan itu tampil
  di tab **Antrean**, tempat Anda dapat menghapus atau menghentikannya, dan berlanjut setelah aplikasi dimulai ulang.
  Program memintanya dengan `"queue": true` di `/rpc`.
* **Menekan Buat dua kali tidak menghentikan ucapan:** di Bicara, **Hentikan** muncul di tempat **Buat**, sehingga klik
  ganda pada **Buat** memulai ucapan lalu langsung menghentikannya. Kini Mimvox mengabaikan tekanan pada **Hentikan**
  sesaat setelah **Buat**.
* **Seluruh buku dibacakan ulang dengan suara lain:** pilih suara lain untuk buku yang sudah selesai atau dijeda, lalu
  **Bacakan ulang 12 bab** membacakan ulang bab yang sudah dibacakan dengan suara yang dipilih sekarang. Sejak 0.9.0 hal
  ini tidak dapat dijangkau di aplikasi, dan setiap bab harus dibacakan ulang satu per satu. Membacakan ulang bab tidak
  lagi membuatnya hilang bila suara buku sudah dihapus atau tidak boleh dipakai: Mimvox kini memeriksanya lebih dulu dan
  menyimpan file lama.
* **Komputer yang membantu memberi tahu apa yang dikerjakannya:** jendelanya menampilkan berapa banyak ucapan yang sudah
  dibuat untuk komputer lain dan seberapa cepat, serta memberi tahu saat menyiapkan model suara atau menunggu bagian
  berikutnya.
* **Buku hanya membacakan bab yang dicentang:** hapus centang bab pada buku yang dijeda dan pembacaan berlanjut tanpa
  bab itu; kemajuan, durasi, dan sisa waktu hanya menghitung bab yang dicentang. Selama dibacakan, layar buku
  menampilkan apa yang dikerjakan tiap komputer, berapa banyak ucapan yang dibuatnya, dan seberapa cepat.
* **Penyiapan yang dihentikan di saat yang salah bisa diperbaiki:** jika **Batal** ditekan saat penyiapan mengganti
  paket, sebuah model suara bisa tidak mau berjalan lagi, dan mengulang penyiapan tidak membantu. Kini penyiapan
  berikutnya memperbaikinya.

## 0.13.3

* **Tanda tekanan dalam teks Rusia sampai ke Chatterbox:** Chatterbox membaca semua huruf sebagai huruf kecil, dan tanda
  tekanan (+ sebelum vokal yang ditekan atau tanda akut) sampai kepadanya sebagai huruf kapital, sehingga hilang. Kini
  tanda itu sampai ke Chatterbox sebagai tanda akut setelah vokal.
* **Huruf di samping angka:** dalam bahasa Ukraina, Rusia, dan Belarus, huruf kapital yang ditulis menyatu dengan angka
  (kelas 5А, rumah 12А, Ту-154А) melebur dengan angka itu dan dibaca sebagai vokal bertekanan. Kini huruf itu dibaca
  terpisah: п'ять А.
* **Tanda tekanan berfungsi di lebih banyak tempat:** tekanan yang ditulis dengan huruf kapital (замОк) kini juga sampai
  ke HolosTTS dan Chatterbox, tanda dalam kata berhuruf kapital semua (ЗАМ+ОК) tidak lagi hilang, dan kata bertanda di
  samping angka mempertahankan tata bahasanya: 5 тр+авня.
* **Fonem OmniVoice dibaca dengan benar:** angka tekanan dalam [B EY1 S] tadinya dibaca sebagai kata.
* **Bahasa Turki dengan Chatterbox:** ı tidak lagi berubah menjadi i.
* **Buku berbahasa Persia dan bahasa-bahasa India:** karakter penyambung tak terlihat, yang merupakan bagian dari ejaan,
  tidak lagi dihapus saat impor.
* **Lebih sedikit label di mode komersial:** model atau modul yang hanya untuk penggunaan pribadi tampil abu-abu dan
  menjelaskan alasannya saat penunjuk diarahkan; label "Hanya untuk penggunaan pribadi" di sampingnya sudah hilang.
* **Memasang modul tidak lagi menghentikan aplikasi:** mesin suara tetap berjalan saat modul dipasang, jadi rekaman bisa
  dihapus dan suara bisa dibuat; mesin dimulai ulang setelah pemasangan dan pekerjaan yang sedang berjalan selesai.
* **Tidak ada tawaran pasang kedua:** setelah modul terpasang, layar tidak lagi menawarkan selama beberapa detik untuk
  memasangnya lagi.
* **Kemajuan unduhan yang benar:** unduhan model hanya menghitung berkasnya sendiri, jadi tulisan program lain ke drive
  tidak lagi menggelembungkannya, dan bilah tidak lagi berhenti di 97%.

## 0.13.2

* **Teks lisensi versi Mac App Store:** kini menyebut Vadym Hevlich, yang menerbitkan Mimvox di App Store, sebagai
  pihak yang memberikan lisensi di sana. Tidak ada hal lain yang berubah, dan tidak ada yang berubah di versi lain.

## 0.13.1

* **Desain suara dengan VoxCPM2 dalam lebih banyak bahasa:** jika dots.tts juga terpasang, suara yang Anda gambarkan
  kepada VoxCPM2 juga berbicara dalam bahasa seperti Ukraina, Ceko, dan Rumania, dengan pelafalan penutur asli. Ini juga
  berfungsi dalam mode komersial.
* **Daftar bahasa di Desain lebih informatif:** daftar itu menunjukkan seberapa jelas setiap bahasa diucapkan dan apakah
  perlu dots.tts. Jika Anda memilih bahasa yang memerlukannya atau model yang belum terpasang, Desain menawarkan untuk
  memasangnya.
* **dots.tts kini jauh lebih jarang membuat klip senyap:** sesekali ia menghasilkan beberapa detik keheningan, bukan kalimat.
* **Pemberitahuan API sesuai dengan mode:** saat API diaktifkan dalam mode komersial, tidak lagi tertulis bahwa
  penggunaan komersial tidak diizinkan.
* **Satu suara dalam satu file:** **Simpan ke file…** pada sebuah suara menyimpannya, beserta klip referensi dan model
  terlatihnya, sebagai satu file `.mimvoice`. Di komputer lain, buka dengan **Impor model suara…** > **Buka file
  suara…**.

## 0.13.0

* **Petunjuk tekanan untuk bahasa Rusia:** jika bahasa Rusia dipilih di **Gaya** > **Bahasa**, Bicara dan Buku
  menunjukkan cara menandai tekanan kata: + sebelum vokal yang ditekan, seperti м+ука.
* **Tanda milik Mimvox sendiri di dalam suara:** ucapan yang dihasilkan kini membawa perubahan kenyaringan yang sangat
  kecil sebagai pengganti watermark Perth dari Resemble AI, supaya Mimvox dapat mengenali ucapannya sendiri. Ucapan dari
  Chatterbox tetap membawa Perth juga.
* **Periksa file:** **Pengaturan** > **Periksa file** mencari tanda itu di dalam suara file audio atau video dan memberi
  tahu di mana tanda itu terdengar. Ini bekerja tanpa internet. File yang dibuat dengan versi 0.12.3 atau sebelumnya
  tidak punya tanda yang dapat dibaca.
* **Lisensi untuk penggunaan komersial:** sakelar baru **Pribadi** / **Komersial** di bagian atas jendela memungkinkan
  Anda menjual hasil buatan Anda, dengan lisensi yang dibeli sekali: [lisensi
  komersial](https://hevlich.com/mimvox/commercial). Mode Komersial meredupkan OmniVoice, suara yang dirancang
  dengannya, dan tekanan kata bahasa Ukraina yang tepat, serta menulis nomor lisensi Anda ke ucapan yang Anda buat di
  sana. Mode Pribadi tetap gratis. Mode Komersial memerlukan model suara yang boleh dipakai secara komersial, misalnya
  ZONOS3-Mini (2,7 GB): pasang salah satunya lebih dulu jika Anda hanya punya OmniVoice.
* **Lisensi komersial dengan `mimvox-server`:** `mimvox-server licence` memuat lisensi, memilih mode, dan menampilkan
  statusnya. Jika mode Komersial dipilih, server tidak akan berjalan tanpa lisensi yang sah.
* **Kartu kecil tentang lisensi:** tanpa lisensi, aplikasi menampilkannya di sudut paling banyak sekali sehari, 5 sampai
  10 menit setelah dijalankan dan tidak pernah saat sedang bekerja. **Jangan tampilkan lagi** menyembunyikannya untuk
  seterusnya.

### Perubahan besar

* **Versi lama:** jendela Pembaruan tidak lagi menawarkan versi sebelum versi ini. Versi-versi itu tidak mengenal mode
  Pribadi dan Komersial maupun lisensi. Semuanya tetap ada di [halaman rilis](https://github.com/tarpetos/mimvox/releases).

## 0.12.3

* **ZONOS3-Mini berbicara dengan jelas di Mac:** di Apple Silicon ucapannya kebanyakan tidak bermakna dan butuh beberapa
  menit. Kini di sana model ini berjalan di prosesor, yang untuk model ini beberapa kali lebih cepat daripada GPU Mac.
* **Angka, tanggal, dan waktu diucapkan dengan benar:** di sebagian besar bahasa, angka sebelum kalimat baru terpotong
  menjadi dua ("2026. Lalu" terdengar seperti "dua ratus dua, 6"), begitu pula tanggal seperti `28. října` dan `28.
  Oktober`. Tanggal (`28.10.2026`), waktu (`17:45`), angka besar (`1.250.000`), dan rentang (`10–20`) kini dibaca
  seperti orang mengucapkannya, dalam 39 bahasa yang angkanya diubah Mimvox menjadi kata.
* **Satuan dan singkatan bahasa Ceko diucapkan lengkap:** `799 Kč`, `15 %`, `130 km/h`, `např.`, `atd.`, dan `ul.` dulu
  dieja atau terdengar seperti derau. Kini semuanya dibaca sebagai kata dalam bentuk yang benar, begitu pula `2 knihy`
  ("dvě knihy"), `do 5 km`, dan `Karel IV.`.
* **Aplikasi dalam bahasa Ceko:** setiap layar, pesan mesin suara, catatan rilis, dan README. Di sistem berbahasa Ceko,
  bahasa ini dipilih saat pertama kali dijalankan; bendera di bilah atas beralih ke bahasa ini.
* **Pelatihan suara memakai GPU Intel juga tanpa git:** penyiapan hanya bisa menyiapkannya untuk GPU Intel di komputer
  yang memiliki git; di komputer lain pelatihan berjalan di prosesor. Di komputer dengan GPU Intel, Mimvox yang sudah
  terpasang meminta penyiapan dijalankan lagi. Jika GPU tidak dapat menjalankan suatu langkah pelatihan, prosesor
  melanjutkannya. Pelatihan di GPU Intel kini juga lebih cepat dan memakai lebih sedikit memori.

## 0.12.2

* **Tidak ada lagi galat palsu saat modul dipasang:** setiap tab menyatakan mesin tidak berjalan dan meminta menekan
  **Coba lagi**, padahal tombol itu tidak ada di layar. Kini aplikasi menyatakan bahwa penyiapan sedang berjalan dan
  mesin akan mulai lagi dengan sendirinya.
* **ZONOS3-Mini mengucapkan kalimat pendek satu kali saja:** kalimat berisi 3 sampai 5 kata sering diucapkan dua kali
  atau diakhiri ocehan tidak jelas, terutama dengan aksen Amerika.
* **Tanda gaya ZONOS3-Mini berfungsi dalam bahasa Inggris:** pengonversi aksen menghapus `[whisper]`, `[shout]`,
  `[sad]`, `[happy]`, dan `[angry]`. ZONOS3-Mini hanya mengambil warna suara dari klip, jadi kini berbicara tanpa
  pengonversi itu, dan pilihan **Aksen** tidak ditampilkan untuknya.
* **Konversi suara berfungsi dengan suara yang belum dilatih:** file dikonversi dari sampel pendeknya, dengan
  pengonversi dari modul **Aksen asli**. Suara terlatih tetap memakai modelnya sendiri dan lebih mirip, jadi mode ini
  menyarankan pelatihan dan punya tombol untuk itu.
* **Pengaturan API sudah diterjemahkan sepenuhnya:** tombol di samping port (**Terapkan**) dan pesan tentang mengapa API
  tidak dapat dimulai tetap berbahasa Inggris dalam semua bahasa.
* **ZONOS3-Mini tidak melewatkan apa pun dan benar-benar berteriak:** dengan beberapa suara, kadang yang keluar hanya
  keheningan, bukan kalimatnya, dan baris berisi satu atau dua kata sering berakhir dengan ocehan tak jelas. Setiap
  tanda gaya kini punya bunyinya sendiri: `[whisper]` benar-benar berbisik, `[sad]` lebih rendah, lambat, dan pelan,
  `[happy]` dan `[angry]` tidak lagi berteriak, sedangkan `[shout]` berteriak.
* **Pesan tentang bagian yang belum terpasang kini memberi tahu apa yang harus dilakukan di aplikasi:** untuk
  terjemahan, penghapus musik, dan aksen asli, pesan itu menyebut penyiapan atau skripnya. Kini pesan itu mengarah ke
  **Pengaturan** > **Modul**.
* **Aksen asli memakan separuh ruang:** modul ini sekarang 1,1 GB, bukan 2 GB. Modul ini memakai pengonversi suara
  Chatterbox, bukan Seed-VC, dan berbagi berkasnya dengan modul **Chatterbox**. Setelah pembaruan, aplikasi meminta
  penyiapan dijalankan sekali; penyiapan lalu menghapus pengonversi lama.
* **ffmpeg terpasang dengan andal:** penyiapan di Windows dan Linux bisa gagal dengan "HTTP Error 404" saat build ffmpeg
  terbaru sedang diganti di servernya. Penyiapan kini memakai satu build tetap, ffmpeg 9.1, dan memeriksa berkasnya
  sebelum dipakai.

## 0.12.1

* **Pemasangan model tidak lagi tampak macet:** di 0.12.0 progres berhenti di 1,3 GB padahal unduhan masih berjalan.
  Kini penyiapan menanyakan ukuran sebenarnya ke server sebelum mengunduh, dan aplikasi menampilkan model mana yang
  dipasang. Setelah **Batal**, percobaan berikutnya hanya menghitung yang tersisa.
* **Ukuran modul yang sebenarnya:** ukuran di samping setiap modul kini adalah yang masih harus diunduh komputer Anda,
  ditanyakan ke server, atau ruang yang dibebaskan saat modul dihapus. Sebelumnya aplikasi menampilkan angka tetap.

## 0.12.0

* **Dua model kloning suara lagi:** ZONOS3-Mini (3,7 GB, 43 bahasa) lebih cepat daripada OmniVoice dan mengikuti `[whisper]`,
  `[shout]`, `[sad]`, `[happy]`, dan `[angry]`. dots.tts (6,6 GB, 52 bahasa) sekitar 2 kali lebih lambat. Keduanya
  berjalan di kartu grafis dan di prosesor. Pasang di **Pengaturan** > **Modul**.
* **Mimvox di Docker:** image `ghcr.io/tarpetos/mimvox` menjalankan API lokal dan server MCP tanpa jendela, di kartu
  NVIDIA atau prosesor, dengan model di dalam volume.
* **Menyiapkan server tanpa layar:** paket Linux kini dapat disiapkan dari terminal, seperti dijelaskan di [On a
  server](https://github.com/tarpetos/mimvox/blob/master/docs/usage.md#on-a-server); sebelumnya penyiapan berhenti
  karena tidak menemukan uv. Saat dijalankan tanpa layar, `mimvox` memberitahukannya alih-alih mogok, dan `mimvox
  --version` menampilkan versinya.
* **Pembaruan untuk .deb:** pemasangan `.deb` kini diperbarui seperti yang lain. **Perbarui** di aplikasi memasang versi
  baru tanpa kata sandi, dan `apt upgrade` juga membawanya. Untuk itu paket menambahkan sumber paketnya sendiri yang
  ditandatangani; versi Anda saat ini perlu satu pemasangan manual terakhir.
* **Tab langsung berganti:** perpindahan antara Suara, Bicara, Sunting, dan Desain tidak lagi memakai efek pudar, yang
  lambat dan tersendat di layar 4K.
* **Menghapus tanpa lompatan:** setelah Anda menghapus suara atau versi di Desain, sisa daftar bergeser ke tempatnya,
  dan suara berikutnya dalam daftar menjadi aktif. Tombol putar pada versi kini memiliki garis tepi.
* **MP3, MP4, dan format lain bisa dibuka di Mac:** Mimvox tidak menemukan ffmpeg di sana, bahkan milik Homebrew, dan
  menolak semua file selain WAV, FLAC, OGG, dan AIFF. Penyiapan kini memasang salinannya sendiri, dan aplikasi yang
  belum memilikinya meminta penyiapan dijalankan lagi. Saat file ditolak, pesannya menyebutkan format yang berfungsi di
  komputer Anda ([#360](https://github.com/tarpetos/mimvox/issues/360)).
* **Terjemahan lebih baik di Sunting:** Terjemahkan & sulih suara kini memakai Hy-MT3 (Apache-2.0), bukan NLLB-200.
  Model ini hampir tidak pernah melewatkan kalimat dan lebih akurat di sebagian besar bahasa. Pembaruan berikutnya
  mengunduhnya (1,4 GB, ditambah 5,1 GB dengan terjemahan lebih baik) dan menghapus model lama. Bahasa Bosnia
  diterjemahkan sebagai bahasa Kroasia.
* **Tiga bahasa baru:** Mimvox berbicara dalam bahasa Gujarati, Odia, dan Makedonia, dengan OmniVoice atau dots.tts, dan
  punya teks bacaan untuk merekam suara dalam ketiga bahasa itu.
* **Semua bahasa tanpa OmniVoice:** VoxCPM2, Chatterbox, ZONOS3-Mini, dan dots.tts bersama-sama berbicara dalam semua
  70 bahasa. [Seberapa jelas tiap model dalam tiap bahasa](https://github.com/tarpetos/mimvox/blob/master/docs/voice-benchmark.md).
* **Transkrip yang benar dalam 19 bahasa lagi:** Omnilingual ASR opsional (3,9 GB) menuliskan dengan benar bahasa
  Georgia, Burma, Khmer, Laos, Ibrani, Bengali, Malayalam, dan 12 bahasa lain yang sering salah di Whisper: kata-kata
  dalam sampel suara, yang menjadi dasar salinan suara, dan transkrip di **Sunting**. Aplikasi menawarkannya saat bahasa
  seperti itu dipilih, dan modul ini ada di **Pengaturan** > **Modul**.
* **API dan asisten AI bisa lebih banyak:** alat MCP menerima opsi bicara aplikasi (kualitas, ekspresi, kemiripan suara,
  aksen Amerika asli, tekanan kata bahasa Ukraina yang tepat) serta model dan penerjemah di `dub_video`, yang kini juga
  mengisi suara file audio. Alat baru memberi suara sampel per bahasa (`voice_sample`) dan menambah bab ke buku,
  membacanya ulang, atau mengubah pengaturannya (`manage_book`); `voice_recordings` menghapus derau dari rekaman. API
  yang kompatibel dengan OpenAI hanya menampilkan model yang terpasang, menerima opsi yang sama, dan menuliskan ucapan
  di `/v1/audio/transcriptions`.
* **Chatterbox menyelesaikan kalimatnya:** sebelumnya kalimat panjang dalam bahasa Mandarin, Jepang, dan Korea
  terpotong.
* **Aksen asli tidak lagi lebih keras dari rekaman Anda:** sebelumnya bisa 6 dB lebih keras, dan bunyi paling
  keras terpotong.
* **Penghapus musik lebih bersih:** Sunting dan referensi suara kini memisahkan suara dan musik dengan Mel-Band
  RoFormer, bukan Hybrid Demucs. Suara maupun latarnya jadi lebih bersih. Prosesnya lebih lambat: 10 menit audio butuh
  sekitar 20 detik di RTX 4070, dan lebih dari 20 menit tanpa kartu grafis. Pembaruan berikutnya mengunduhnya (0,9 GB)
  dan menghapus model lama.
* **Otomatis memilih model yang paling jelas:** di Bicara, Buku, dan Sunting, **Otomatis** memakai model terpasang yang
  menurut pengukuran kami berbicara bahasa itu paling jelas, bukan lagi yang pertama di daftar. Pilih model berdasarkan
  namanya untuk selalu memakai model itu.
* **Baris yang rata di Buku:** baris tentang membagi bab panjang dan baris tentang daftar tunggu kini berada tepat di
  tengah di antara garis pemisahnya.
* **Daftar buku lebih jelas:** buku yang berhenti sebelum ada yang dibacakan kini menampilkan “belum dibacakan”, bukan
  “0 dtk”, dan baris tidak lagi terputus di antara angka dan satuannya.
* **Kualitas dan kecepatan setiap model:** menu Model menunjukkan seberapa jelas tiap model berbicara bahasa yang
  dipilih (**Baik**, **Cukup**, atau **Lemah**) dan seberapa cepat modelnya, dan daftar bahasa di Bicara dan Sunting
  menunjukkan kejelasan tiap bahasa. Arahkan penunjuk ke tanda untuk melihat artinya. Semuanya berasal dari pengukuran
  kami.

## 0.11.1

* **Penyiapan di openSUSE dan sistem Linux lain yang menyimpan sertifikat di tempat yang berbeda dari Ubuntu:** AppImage
  mengunduh model; sebelumnya setiap unduhan gagal dengan `FileNotFoundError`.
* **API lokal dan MCP kembali setara dengan aplikasi:** kesalahan menyertakan `reason` (misalnya `loading` atau
  `path.denied`), deskripsi API di `/docs` mencakup kartu grafis AMD dan Intel, semua komponen, serta pengaturan yang
  dipakai untuk melanjutkan pembacaan buku, dan asisten AI mengetahui setiap metode mesin.

## 0.11.0

* **Penghapus derau yang lebih baik hanya berjalan di kartu grafis:** rekaman yang dibersihkan saat suara sedang
  dilatih, atau saat kartu tidak punya ruang, dikirim ke Inworld Voice Isolator di prosesor, yang berjalan lebih lama
  daripada waktu tunggu mesin (puluhan menit untuk satu menit ucapan dengan build AMD) lalu gagal. Kini salinan itu
  dibuat oleh penghapus derau bawaan dalam hitungan detik, dan komputer tanpa kartu grafis tidak lagi memasang modul
  ini.
* **GPU AMD di Windows:** kartu Radeon RX 6000 dan yang lebih baru menjalankan Mimvox di GPU pada Windows, dengan build
  ROCm PyTorch dari AMD. Instalasi yang disiapkan di prosesor pindah ke kartu pada pembaruan berikutnya.
* **GPU Intel, baru dan belum diuji di perangkat keras sungguhan:** kartu Intel Arc dan prosesor Core Ultra dengan
  grafis Arc menjalankan Mimvox di GPU pada Windows dan Linux. Jika Anda punya, ceritakan hasilnya di
  [#233](https://github.com/tarpetos/mimvox/issues/233).
* **Penyiapan menerima `--backend cuda|rocm|xpu|cpu`** untuk kartu yang tidak ditemukannya sendiri.
* **Modul yang berhenti di tengah jalan terpasang pada percobaan berikutnya:** saat menambahkan Pelatihan suara atau
  Aksen asli berhenti ketika filenya sedang dibongkar (Batal, aplikasi ditutup, aplikasi tertutup mendadak), setiap
  percobaan berikutnya gagal dalam satu detik dan aplikasi hanya menampilkan "terjadi kesalahan saat memasangnya". Kini
  penyiapan menyelesaikan modul di atas apa yang tertinggal.
* **Modul terpasang meski git lain berada lebih dulu di PATH:** di Windows, menambahkan Pelatihan suara atau Aksen asli
  langsung gagal saat git milik program lain (seperti milik devkitPro) berada sebelum Git for Windows di `PATH` dan
  tidak dapat memeriksa sertifikat GitHub. Kini, jika git tidak dapat mengambil kode sumber modul, penyiapan
  mengunduhnya sebagai arsip.
* **Setup menyimpan log:** semua yang dicetak setup saat memasang, memperbarui, atau memindahkan folder data kini
  ditulis ke `logs/setup.log` di folder data (di folder pengaturan Mimvox jika folder data tidak bisa dipakai), dan
  setup atau pemasangan modul yang gagal menampilkan tombol Buka log, sehingga penyebabnya bisa dibaca.
* **Pencopotan menghapus folder data bernama non-Inggris atau berjalur panjang:** di Windows, menghapus mesin suara
  beserta modelnya, atau semuanya, tidak menyentuh folder data jika jalurnya berisi huruf seperti Kiril
  (`D:\Мої голоси\дані`) atau lebih dari 260 karakter, sehingga puluhan gigabita tetap ada di disk.
* **Pembaruan di folder data dengan `:` pada jalurnya:** di Linux dan macOS aplikasi tidak bisa memperbarui instalasi
  yang folder datanya memiliki `:` pada jalurnya (misalnya `~/old:install`): penyiapan langsung berhenti dan aplikasi
  hanya menampilkan kegagalan umum. Kini aplikasi memperbarui instalasi seperti itu dengan cara yang sama seperti
  `setup.sh`.
* **Jalur diperiksa oleh sistem:** file, folder, atau nama file yang tidak dapat dipakai (folder di tempat yang
  membutuhkan file, nama yang akan diubah Windows, misalnya yang berakhir dengan titik, jalur yang terlalu panjang untuk
  Windows, folder yang tidak ada) kini ditolak dengan kalimat yang jelas, bukan dengan galat teknis, aplikasi yang
  tertutup mendadak, atau file yang tersimpan di folder lain.
* **`MIMVOX_FFMPEG` dan `MIMVOX_UV` ketat:** jika salah satunya diatur dan tidak menunjuk ffmpeg atau uv, Mimvox memberi
  tahu dan tidak berjalan, alih-alih diam-diam memakai salinan lain; pengaturan folder dan file `MIMVOX_*` lainnya
  diperiksa dengan cara yang sama.
* **Catatan lokasi pemasangan yang rusak membuka layar awal:** jika `location.toml`, yang mencatat tempat Mimvox
  dipasang, tidak dapat dibaca atau menunjuk folder yang tidak dapat dipakai, aplikasi membuka layar awal dengan
  peringatan untuk memilih lagi lokasi pemasangan, dan penyiapan berhenti, alih-alih keduanya memakai folder bawaan.
* **Jalur sampai ke program lain apa adanya:** ffmpeg, uv, mesin, dan pengelola berkas menerima jalur yang mereka baca
  sebagai berkas yang sama; entri `PATH` dan `PYTHONPATH` milik Anda tetap tidak berubah; memindahkan data, menghapus
  lingkungan, dan mencopot pemasangan berfungsi di folder yang lebih dalam dari 260 karakter. Folder yang namanya memuat
  `;` (Windows) atau `:` (Linux, macOS) ditolak dengan satu kalimat saat dipilih, karena program di dalamnya tidak akan
  ditemukan. Folder data yang dicapai lewat tautan (symlink) kini dapat dipindahkan seperti folder lain, dan pemindahan
  yang gagal membuat Mimvox tetap memakai folder lama.
* **Disk penuh, file yang sedang dipakai, atau folder data yang hilang dijelaskan dengan jelas:** saat disk penuh,
  program lain memegang sebuah file, sebuah folder hanya-baca, atau drive folder data hilang ketika Mimvox bekerja,
  Mimvox menyampaikannya dengan kalimat yang jelas alih-alih “Terjadi kesalahan”, dan hasil, ekspor, atau subtitel yang
  terpotong tidak tertinggal seolah sudah selesai. Ekspor sebagai WAV ke disk penuh mempertahankan file yang sudah ada,
  dan pengaturan yang tidak bisa disimpan (disk penuh, drive hanya-baca) diberitahukan lewat peringatan, sementara
  pengaturan lama tetap seperti semula.
* **Pemindahan data yang terhenti bisa dijalankan lagi:** pemindahan folder data yang berhenti, karena disk penuh atau
  karena dihentikan, selesai saat Anda menjalankannya lagi, tanpa ada file runtime yang tertinggal terpotong; menghapus
  sebuah bagian di drive hanya-baca berakhir dengan pesan, bukan kesalahan teknis.
* **Suara yang penghapusannya terhenti tetap ada di daftar:** saat program lain memegang file dari suara yang Anda
  hapus, suara itu tetap ada di daftar dan aplikasi menjelaskan sebabnya, sampai suara itu bisa dihapus.
* **File yang disebut mesin juga diperiksa:** hasil atau file lain dari jawaban mesin diperiksa oleh sistem sebelum
  aplikasi memakainya, dan file yang tidak bisa dipakai ditolak dengan sebuah kalimat.

## 0.10.5

* **uv 0.13.13:** penginstal serta `setup.sh` / `setup.cmd` kini membawa uv 0.13.13, bukan 0.12.18, versi terakhir dari
  seri lama yang masih memotong jalur berspasi di beberapa argumen.
* **Lokasi instalasi di Windows:** folder data yang jalurnya terlalu panjang untuk Windows (lebih dari 80 karakter,
  dengan jalur panjang dimatikan) kini langsung ditolak dengan kalimat yang jelas, alih-alih penyiapan gagal di tengah
  jalan; tanda kutip di sekitar lokasi yang ditempel dibuang, dan aplikasi juga menjalankan mesinnya dari folder yang
  jalurnya memuat `;`.
* **Buku panjang tidak lagi menghabiskan memori:** tanda air yang tak terdengar menahan sekitar 20 MB memori untuk
  setiap potongan ucapan yang ditandainya, sehingga buku panjang bisa memenuhi seluruh memori komputer dalam beberapa
  jam; di Windows desktop bisa berhenti merespons. Kini tanda air tetap di bawah 1 GB, sepanjang apa pun bukunya.
* **Pelindung memori di Windows hanya menghitung file paging yang benar-benar bisa diperbesar Windows:** pelindung itu
  mengira file paging yang dikelola Windows bisa mencapai tiga kali RAM, padahal Windows menghentikannya pada
  seperdelapan disknya, sehingga pelindung bisa membiarkan Mimvox memakai lebih banyak memori daripada yang dimiliki
  komputer.

## 0.10.4

* **Penyiapan kembali berjalan di Windows:** di 0.10.2 dan 0.10.3 aplikasi yang terpasang tidak bisa memasang mesin
  suara dan model suara di Windows ("invalid value ... for '--constraints'"). Aplikasi memberikan foldernya ke penyiapan
  dalam bentuk panjang Windows `\\?\D:\...`, yang diubah penyiapan menjadi alamat file yang salah. Linux dan macOS tidak
  terdampak.
* **Catatan daftar tunggu muncul sejak awal untuk buku yang panjang:** Buku hanya menampilkan catatan tentang pembacaan
  lebih cepat di cloud setelah waktu pembuatan diketahui, jadi di Mac, dan untuk model tanpa perkiraan kecepatan,
  catatan itu baru muncul setelah bab pertama. Selama kecepatan belum diketahui, catatan kini muncul bila buku tergolong
  panjang untuk kecepatan apa pun yang bisa dicapai komputer: lebih dari setengah jam audio di Mac atau prosesor, lebih
  dari lima jam di kartu grafis. Waktu pembuatan tetap baru muncul setelah diketahui.

## 0.10.3

* **Waktu untuk membuat buku kembali tepat:** 0.10.2 menyimpan satu kecepatan terukur untuk semua cara membaca, sehingga
  setelah buku berbahasa Ukraina dibacakan oleh HolosTTS, sekitar 50 kali lebih cepat dari waktu nyata, buku berbahasa
  Inggris yang dibacakan oleh OmniVoice menampilkan menit, bukan jam. Kini kecepatan terukur hanya berlaku untuk model,
  kualitas, suara, bahasa, dan jumlah suara yang sama; dengan pengaturan lain, Buku menampilkan perkiraan berdasarkan
  kartu grafis sampai satu bab dibacakan. Jika tidak ada bab yang dipilih, Buku tidak menampilkan waktu.
* **Mulai ulang setelah pembaruan:** baris AppImage di menu mengarah ke versi baru begitu versi itu terpasang, juga jika
  pembaruan dipasang saat aplikasi ditutup, dan aplikasi yang dimulai ulang menunggu aplikasi lama tertutup, alih-alih
  kadang tidak terbuka.

## 0.10.2

* **Instalasi berjalan di folder yang namanya berisi spasi:** pemasangan mesin ucapan dan model suara gagal dengan
  “File not found” jika Mimvox atau folder datanya berada di jalur yang berisi spasi, seperti `D:\Program Files`.
  Sudah diperbaiki di Windows, macOS, dan Linux.
* **Jalur lain dengan karakter yang tidak biasa:** foto dengan `%` di nama atau foldernya kini tampil dan bisa masuk
  ke video; **Tampilkan di folder** di Windows memilih file meski jalurnya berisi spasi atau koma; program uninstal
  menemukan folder data dengan huruf non-ASCII, seperti `D:\Тарас\mimvox`; suara karakter juga bisa dimulai dari
  folder seperti itu; baris AppImage di menu Linux menjalankan aplikasi meski nama folder home berisi `%`.
* **ffmpeg di Linux kini diambil dari GitHub:** jika ffmpeg belum terpasang, instalasi mengunduh build portabel. Situs
  asalnya sering tidak merespons tepat waktu, sehingga langkah itu gagal; kini instalasi memakai build yang sama
  seperti di Windows.
* **Lama sebuah pekerjaan, sebelum dimulai:** Buku menampilkan waktu untuk membuat bab yang dipilih, mula-mula
  berdasarkan kartu grafis atau prosesor, lalu setelah satu bab dibacakan, berdasarkan kecepatan nyata komputer ini.
  Bicara menampilkannya di samping jumlah kata jika ucapannya lebih dari satu menit, Latih memberi tahu berapa lama
  pelatihan berlangsung di komputer ini, dan Sunting menyebutkannya sebelum sulih suara berdasarkan hasil sebelumnya.
* **Daftar tunggu untuk lisensi sekali bayar yang direncanakan:** Buku (untuk pekerjaan lebih dari 30 menit), Latih,
  dan pemberitahuan “GPU tidak ditemukan” punya baris dengan **Gabung daftar tunggu**, yang membuka halaman web;
  aplikasinya sendiri tidak mengirim apa pun. **Jangan tampilkan lagi** menyembunyikan baris itu untuk seterusnya.
  Mimvox sendiri tetap gratis.
* **OmniVoice kini berbicara dalam enam bahasa lagi:** Ibrani, Melayu, Tagalog, Khmer, Laos, dan Burma, sehingga
  bahasa-bahasa ini bisa dipakai tanpa VoxCPM2 atau Chatterbox. Jika VoxCPM2 terpasang, Otomatis dan Desain tetap
  memilihnya untuk bahasa Ibrani, Khmer, Laos, dan Burma, karena dalam bahasa-bahasa itu ucapannya lebih jelas.
* **Catatan rilis juga ikut berganti bahasa:** jendela Pembaruan menampilkan catatan dalam bahasa saat aplikasi
  dibuka, sampai aplikasi dimulai ulang. Judul di pemutar, catatan rekaman, pesan instalasi dan pelatihan, serta galat
  port API kini juga langsung berganti.

## 0.10.1

* **Menghapus derau latar dari rekaman:** rekaman yang tersimpan punya sakelar **Asli | Tanpa derau** di samping
  **Putar rekaman**. **Tanpa derau** memakai salinan tanpa derau latar untuk pelatihan, klip referensi, dan Bicara;
  **Asli** mengembalikan rekaman tanpa perubahan. Derau dihapus selagi Anda merekam (DPDFNet2 dari Ceva, berbasis
  DeepFilterNet, model 10 MB yang berjalan di prosesor), sehingga salinannya sudah siap saat Anda berhenti, bahkan di
  komputer tanpa kartu grafis. Beralih saat rekaman diputar akan melanjutkan dari posisi yang sama, sehingga keduanya
  mudah dibandingkan. Komponen opsional **Penghapus derau lebih baik** di Pengaturan > Modul menghasilkan salinan yang
  lebih bersih (Inworld Voice Isolator), yang dibuat saat Anda pertama kali menekan **Tanpa derau**. Versi ini
  memerlukan pembaruan penyiapan.
  Di macOS 13 hanya **Penghapus derau lebih baik** yang berfungsi, karena DPDFNet2 memerlukan macOS 14.
* **Ucapan yang dihasilkan ditandai sebagai buatan AI:** setiap suara yang dibuat Bicara, Buku, Sunting, dan Desain
  (juga lewat API dan MCP) membawa watermark yang tak terdengar (Perth dari Resemble AI), dan file-nya membawa tag
  “AI-generated with Mimvox” yang tetap ada di hasil ekspor dan video.
* **Pelatihan tidak lagi dihentikan karena kurang memori padahal memori masih banyak:** di Linux, jeda singkat, misalnya
  saat pelatihan menyimpan progresnya, dihitung sebagai memori yang menipis meskipun sebagian besar RAM masih bebas.
  Kini Mimvox menghentikan model hanya jika komputer juga harus membaca kembali memori dari disk.
* **OmniVoice bisa memakai suara baru di kartu seperti GTX 1650:** pemeriksaan klip referensi baru gagal di sana, karena
  bobot setengah presisi Whisper memberi hasil yang tidak valid di kartu seperti itu. Kini Whisper dijalankan ulang
  dengan presisi penuh dan tetap begitu selama sisa sesi.
* **MCP mencantumkan model:** alat baru `list_models` memberikan setiap model kloning suara yang terpasang beserta
  bahasanya dan tanda ucapan yang dipakainya. Alat buku dan Ucapkan ulang menyebutkan bahwa tanda juga berlaku di sana,
  dan kini alat-alat itu menyebut Redub sebagai Sunting (Edit), seperti aplikasinya.
* **Mengganti bahasa aplikasi mengubah semua teks sekaligus:** kartu rekaman dimuat ulang dalam bahasa baru, baris galat
  lama hilang, dan langkah instalasi menampilkan namanya dalam bahasa baru.
* **Otomatis kembali ada di daftar model Bicara dalam bahasa Ukraina:** dengan HolosTTS terpasang, daftar menampilkan
  HolosTTS tetapi tidak menampilkan Otomatis.
* **Teks menjauh dari tepi:** bagian rekaman dengan judul dua baris punya ruang di atas dan di bawahnya, dan tombol
  ekspor di kartu Hasil pada Bicara tetap berada di dalam kartu dalam setiap bahasa.

## 0.10.0

* **Aplikasi dalam 15 bahasa:** tombol bendera di bilah atas memilih bahasanya: Inggris, Ukraina, Rusia, Jerman,
  Prancis, Spanyol, Italia, Jepang, Tionghoa Sederhana, Portugis Brasil, Korea, Hindi, Turki, Polandia, dan Indonesia.
  Saat pertama kali dijalankan, aplikasi memilih bahasa sistem. Setiap layar mengikutinya: instalasi, Suara, Bicara,
  Buku, Sunting, Desain, Pengaturan, pemutar, pembaruan, dialog file, pesan galat, dan pesan mesin ucapan itu sendiri
  (galat, langkah instalasi, catatan rekaman, tingkat bacaan, dan preset). Deskripsi Desain untuk VoxCPM2 tetap dalam
  bahasa Inggris, karena modelnya yang membaca deskripsi itu. Klien API dan MCP tetap mendapat bahasa Inggris kecuali
  mereka meminta bahasa lain dengan `engine.language`.
* **Catatan rilis dalam bahasa Anda:** jendela Pembaruan dan tawaran pembaruan menampilkan catatan setiap versi dalam
  bahasa aplikasi.
* **Baris menu dan permintaan mikrofon diterjemahkan:** baris aplikasi di menu Linux dan pertanyaan macOS untuk akses
  mikrofon mengikuti bahasa sistem dalam 15 bahasa yang sama.
* **README dalam 15 bahasa,** masing-masing dengan tombol unduhnya sendiri; bilah bahasa di bawah judul berpindah di
  antara semuanya.
* **Setiap teks muat di jendela terkecil:** dalam ke-15 bahasa pada 1040×620, judul mode di Sunting turun menjadi dua
  baris alih-alih menabrak kartu berikutnya, Buku menjaga tombol baca dan jeda tetap terlihat (bagian suara bisa
  digulir), menu bahasa bisa digulir alih-alih keluar dari jendela, menu ekspor menampilkan semua kontrol fotonya, dan
  teks yang dulu terpotong dengan “…” kini turun ke baris berikutnya. Sebuah tes memeriksa setiap layar dalam setiap
  bahasa pada ukuran itu.
* **Tanda ucapan untuk setiap model:** tulis `[laugh]`, `[sigh]`, `[oh]`, `[ah]`, atau `[hmm]` untuk sebuah suara,
  `[whisper]`, `[shout]`, `[sad]`, `[happy]`, atau `[angry]` untuk membacakan sisa kalimat dengan gaya itu, dan `[slow]`
  atau `[fast]` untuk kecepatannya. Tombol **Tanda** di Bicara menyisipkannya dan memberi tahu kelompok mana yang tidak
  dipakai model yang dipilih dan model mana yang memakainya; tanda disorot di dalam teks, dan sebuah baris di bawahnya
  mencantumkan tanda yang dilewati model. Tanda yang sama berlaku di Buku, Sunting, API, dan MCP
  ([#213](https://github.com/tarpetos/mimvox/issues/213)).
* **Panduan di Bicara:** **Cara kerja tanda** di daftar Tanda menjelaskan tanda ucapan, tekanan kata (`+` sebelum vokal
  yang bertekanan), dan fonem OmniVoice, masing-masing dengan contoh; panahnya kembali ke daftar. Jumlah kata dan durasi
  ucapan pindah ke baris di bawah kotak teks, dan **Buka file teks** menjadi ikon, sehingga baris di atas teks muat
  dalam setiap bahasa.
* **Bicara mengenali teks dalam bahasa lain:** jika teks tampaknya berbahasa lain daripada bahasa yang dipilih, sebuah
  baris di bawah **Bahasa** memberitahukannya, dan **Ganti** memilih bahasa teks tersebut.
* **Empat tab:** Suara (Rekam dan Latih di balik sakelar “1 Rekam | 2 Latih”, progres pelatihan tampil di tab), Bicara,
  Sunting (dulu Redub), Desain; lebar setiap tab mengikuti panjang namanya dalam setiap bahasa.
* **Video diputar di bilah pemutar:** gambarnya tampil sebagai gambar mini di samping judul di setiap layar. Satu klik
  menampilkannya dalam ukuran besar, dan di sana satu klik menjeda atau melanjutkannya; Esc, klik di sampingnya, atau
  tab lain mengembalikannya. Klik dua kali (atau tombol layar penuh) hanya menampilkan gambar di seluruh layar; Esc
  keluar darinya.
* **Volume di bilah pemutar:** sebuah penggeser dan tombol bisukan; levelnya disimpan untuk saat aplikasi dijalankan
  berikutnya.
* **Pesan tidak lagi menutupi tombol:** pesan kini muncul di bawah bilah atas; dulu pesan menutupi tombol Buat dan
  tombol lain di bagian bawah layar selama beberapa detik.
* **Sunting tanpa suara:** baris yang meminta Anda menambahkan suara kini turun ke baris berikutnya alih-alih masuk ke
  bawah tombol utama.
* **Mode Buku tetap cepat dengan buku yang panjang:** hanya bab di dekat bagian daftar yang terlihat yang dibuat, dan
  bab dari buku yang sudah dibacakan tidak lagi di-hash ulang setiap kali digambar ulang. Dengan buku 46 bab, menggambar
  ulang Bicara memakan waktu 0,85 ms, bukan 1,3 sampai 2,1 ms, dan penunjuk yang bergerak di atasnya 0,35 ms per
  bingkai, bukan 0,5. Build pengembangan mengompilasi dependensinya dengan optimasi, sehingga sekitar tiga kali lebih
  cepat.
* **Mac yang sibuk menjalankan model alih-alih menghentikannya:** saat banyak program terbuka, macOS memindahkan memori
  mereka yang menganggur ke swap selagi model dimuat, dan karena itu Mimvox menghentikan OmniVoice padahal 30% RAM masih
  tersedia, sehingga tidak ada yang bisa berbicara. Kini model dihentikan hanya saat Mac membaca kembali memori yang
  di-swap, yaitu saat Mac melambat. Di Mac 24 GB dengan Chrome, Telegram, dan Cursor terbuka, OmniVoice kembali
  berbicara; di samping program yang terus memakai 13 GB, model tetap dihentikan dalam satu detik.
