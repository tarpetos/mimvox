"""Indonesian: times with seconds, ratios, and dates typed with a backslash."""

import re
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.rules import Found, ahead

if TYPE_CHECKING:
    from mimvox_normalizer.language import Language

# "10:55:36": hours, minutes and seconds.
HMS = re.compile(r"(?<![\d:.,])(\d{1,2}):([0-5]\d):([0-5]\d)(?![\d:]|[.,]\d)")
# What tells that it is a time of the day: a clock word before it, a date before it or a time zone after it.
CLOCK = re.compile(r"(?i)(?<!\w)(?:pukul|jam|pkl\.?)[ :]*$")
DATED = re.compile(
    r"(?:(?<!\d)(?:19|20)\d\d|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}),?[ \u00a0]*$"
    r"|(?<!\w)(?:Jan|Feb|Mar|Apr|Mei|Jun|Jul|Agu|Agt|Sep|Okt|Nov|Des)\w*\.?[ \u00a0]*$"
)
ZONE = re.compile(r"[ \u00a0]?(?:WIB|WITA|WIT|GMT|UTC|IST)(?!\w)")
# "4:1" is a ratio, "empat banding satu"; but "Kejadian 1:1" is a chapter and a verse, and "pukul 9:5" no ratio.
RATIO = re.compile(r"(?<![\w:.,;/])(\d{1,2}):(\d)(?![\d:]|[.,]\d)")
NAMED = re.compile(r"(?:(?<!\w)[A-Z][a-z]+\.?|(?i:pukul|jam|pkl\.?|ayat|pasal))[ \u00a0]?$")
LIST = re.compile(r"(?:-\d+)?,?[ \u00a0]?(?:dan |atau |sampai |; ?)?")
# "(17/4\2020)": a backslash typed for the slash before the year.
BACKSLASH = re.compile(r"(?<![\w/])(\d{1,2}/\d{1,2})\\((?:19|20)\d\d)(?!\d)")

# Short forms of a chat that mean nothing else.
CHAT = rules.pairs(
    "gw=gue, bsk=besok, jgn=jangan, tdk=tidak, yg=yang, udh=udah, sdh=sudah, blm=belum, blom=belum, bnyk=banyak, "
    "byk=banyak, tp=tapi, tpi=tapi, klo=kalau, klu=kalau, kmrn=kemarin, skrg=sekarang, skrng=sekarang, dlu=dulu, "
    "dgn=dengan, utk=untuk, krn=karena, karna=karena, jg=juga, bgmn=bagaimana, gmn=gimana, gmna=gimana, knp=kenapa, "
    "knpa=kenapa, ntr=nanti, sy=saya, kpd=kepada, thd=terhadap, dlm=dalam, trs=terus, mksh=makasih, tlg=tolong, "
    "ttg=tentang, jd=jadi, msh=masih, tmn=teman, rmh=rumah, sblm=sebelum, stlh=setelah, gpp=nggak apa-apa, gk=nggak, "
    "ngga=nggak, bbrp=beberapa, spt=seperti, sprti=seperti, dpt=dapat, dtg=datang, brp=berapa, bgt=banget, "
    "bgtt=banget, td=tadi, tf=transfer, sbg=sebagai, dmn=di mana, kmn=ke mana, kpn=kapan, pdhl=padahal, emg=emang, "
    "bkn=bukan, ktmu=ketemu, slmt=selamat, pgn=pengen, sllu=selalu, org=orang, lg=lagi, mlm=malam, gt=gitu, "
    "bln=bulan, thn=tahun, mgg=minggu, smt=semester, brgkt=berangkat, brkt=berangkat, stgh=setengah, stngh=setengah, "
    "msk=masuk, klr=keluar, pkt=paket, hrg=harga, tmpt=tempat, kntr=kantor, sklh=sekolah, sblh=sebelah, dpn=depan, "
    "blkg=belakang, smpe=sampai, smpai=sampai, trmksh=terima kasih, bwt=buat, kyk=kayak, tgs=tugas, ank=anak, "
    "jmlh=jumlah, jml=jumlah, hny=hanya, spy=supaya, lgkp=lengkap, kmr=kamar, dtng=datang, psl=pasal, lsn=lusin, "
    "dtk=detik, mnt=menit, disc=diskon, vs=versus, hrga=harga"
)
# These may be units after a number: "2 hrs", "5 kl".
CHAT_WORDS = {"hrs": "harus", "bs": "bisa", "kl": "kalau", "sm": "sama"}
MONTHS = {"Jan": "Januari", "Feb": "Februari", "Mar": "Maret", "Apr": "April", "Jun": "Juni", "Jul": "Juli"}
MONTHS |= {
    "Agu": "Agustus",
    "Agt": "Agustus",
    "Agust": "Agustus",
    "Agus": "Agustus",
    "Agst": "Agustus",
    "Sep": "September",
}
MONTHS |= {"Sept": "September", "Okt": "Oktober", "Nov": "November", "Des": "Desember"}
SHORT_MONTH = re.compile(rf"(?<![\w.,/-])([12]?\d|0[1-9]|3[01]) ({rules.either([*MONTHS])})(?![\w-])(?:\.(?= \w|,))?")
DAYS = {"Sen": "Senin", "Sel": "Selasa", "Rab": "Rabu", "Kam": "Kamis", "Jum": "Jumat", "Sab": "Sabtu", "Min": "Minggu"}
DAYS |= {"Snn": "Senin", "Rbu": "Rabu", "Kms": "Kamis", "Jmt": "Jumat", "Sbt": "Sabtu", "Mgg": "Minggu"}
DAY = "|".join(DAYS)
FULL_DAY = "Senin|Selasa|Rabu|Kamis|Jum'?at|Sabtu|Minggu|Ahad"
# "sen-jum" too, but "sel-sel" are cells.
DAY_SPAN = re.compile(rf"(?i)(?<![\w.-])({DAY}) ?(?:-|–|s/d|sd|s\.d\.) ?(?!\1)({DAY}|{FULL_DAY})(?![\w'’-])")
# "Sen, Rab & Jum", "tiap Sel", and one before a day or a time: "Sab, 14/12", "Min 15 Des", "Sab 08.00".
DAY_LIST = re.compile(rf"(?<![\w.-])(?:{DAY})(?:(?:, ?| ?[&/+] ?| dan )(?:{DAY}|{FULL_DAY}))+(?![\w-])")
DAY_ALONE = re.compile(
    rf"(?<![\w.-])(?:(?<=[Tt]iap )|(?<=[Hh]ari ))({DAY})(?![\w'’-])"
    rf"|(?<![\w.-])({DAY})(?=, \d{{1,2}}[ /-]| \d{{1,2}}[.:]\d\d(?!\d)| \d{{1,2}}/\d"
    rf"| \d{{1,2}} (?:Jan|Feb|Mar|Apr|Mei|Jun|Jul|Ag|Sep|Okt|Nov|Des)|,? (?:jam|pukul|pkl) \d)"
)
# "Kamis 5/12": a day and a month after the day of the week.
WEEKDAY_DATE = re.compile(rf"(?<!\w)((?:{FULL_DAY}),? )(0?[1-9]|[12]\d|3[01])[/.](0?[1-9]|1[0-2])(?![\w/%-]|[.,]\d)")
# "12-15 Des", "Jan-Mar 2025", "Nov & Des", "awal Jan": short names of months in a range and without a day.
MONTH = rules.either([*MONTHS])
FULL_MONTH = "Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember"
RANGE_MONTH = re.compile(
    rf"(?<![\w.,/-])(\d{{1,2}}) ?[-–] ?(\d{{1,2}}) ({MONTH}|{FULL_MONTH})(?![\w-])(?:\.(?= \w|,))?"
)
MONTH_SPAN = re.compile(
    rf"(?<![\w.-])({MONTH}|{FULL_MONTH})( ?[-–/] ?| ?& ?| dan | s/d | s\.d\. |, )({MONTH}|{FULL_MONTH})(?![\w-])"
)
LONE_MONTH = re.compile(
    rf"(?<![\w.,/-])((?i:awal|akhir|pertengahan|bulan|bln|sejak|mulai|sampai|hingga|per|dari) )?({MONTH})\.?(?![\w-])"
    r"(?P<year> (?:(?:19|20)\d\d|'\d\d)(?![\w-]))?"
)
# "16/12 - 1/1" are two days, but "1/2 - 3/4" is an amount.
TWO_DAYS = re.compile(
    r"(?<![\w.,/-])(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])( ?[-–] ?| s/d | sampai | dan | ?& ?)"
    r"(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])(?![\w/%-]|[.,]\d)"
)
# "exp 09/2026"
MONTH_YEAR = re.compile(
    r"(?i)(?<!\w)((?:exp(?:ired)?|ed|kedaluwarsa|berlaku|sejak|bulan|periode|per|mulai|sampai|hingga|s/d)[.:]? )"
    r"(0?[1-9]|1[0-2])[/-](20\d\d)(?![\w/-]|[.,]\d)"
)
# A full stop between the hour and the minutes: "mulai 8.30", "resepsi 11.00", "18.30 buka pintu".
HOUR_WORD = re.compile(
    r"(?i)(?<!\w)(?:mulai|buka|tutup|berangkat|tiba|datang|sampai|kumpul|selesai|sekitar|resepsi|akad|boarding|acara"
    r"|pagi|siang|sore|malam|besok|nanti|hingga|sebelum|setelah|istirahat|masuk|pulang"
    r"|kick[ -]?off|open gate|check[ -]?in"
    r"|check[ -]?out|registrasi|ibadah|misa|subuh|zuhur|dzuhur|asar|ashar|magrib|maghrib|isya|dari|antara"
    rf"|{FULL_DAY})[:,]? (?:sekitar |jam )?$"
)
NEXT_TIME = r"(?: ?(?:[-–]|s/d|sampai|hingga) ?(?:[01]?\d|2[0-4])\.[0-5]\d(?![\d%]|[.,]\d))"
AMOUNT = (
    r"(?: ?(?:%|°|[xX×](?!\w)|[kK]?[gG][rR]?(?!\w)|[kKcCmM]?[mM][²³23]?(?!\w)|[lL](?!\w)"
    r"|[mM][lL](?!\w)|rb|jt|k(?!\w)|juta|ribu|miliar|triliun|persen|poin|detik|inci|inch|liter|gram|kilo|meter|kali|hektar|ha(?!\w)|ton|[GMK]B|[GMk]Hz))"
)
CLOCKED = re.compile(rf"(?<![\w.,/:$€£%+-])([01]?\d|2[0-3])\.([0-5]\d)(?![\d%]|[.,/]\d|{AMOUNT})(?P<to>{NEXT_TIME})?")
DAY_WORD = re.compile(r"(?i)(?<!\w)(?:tgl\.?|tanggal|libur|cuti|tutup|buka|mulai|dari) $")
OPENS = re.compile(
    r" (?:(?:s/d|sampai|hingga|[-–]) selesai|buka|mulai|berangkat|tiba|kumpul|registrasi|selesai|istirahat"
    r"|pagi|siang|sore|malam)(?!\w)"
)
# "5 t-shirt" are no tons.
LETTERED = re.compile(r"(?<![\w.,/-])\d(?= [a-z]-[a-z]{3})")
# Until five o'clock: "jam 8-5".
HOURS = re.compile(r"(?i)(?<!\w)((?:jam|pukul|pkl\.?):? \d{1,2}) ?[-–] ?(?=\d{1,2}(?![\w]|[-–]))")
# Telephones: "021-5551234", "(021) 555-1234", "1500-123".
PHONE = re.compile(r"(?<![\w.,/-])(?<!\d )(\(0\d{2,3}\)|0\d{2,3})((?:[ -]?\d{3,8}){1,3})(?![\w-]|[.,]\d| \d)")
ABROAD = re.compile(r"(?<![\w.,/+-])\+(62)[ -]?((?:\d[ -]?){8,12})(?![\w-])")
BANK = re.compile(
    r"(?i)((?<!\w)(?:rek|rekening|BCA|BRI|BNI|BSI|BTN|mandiri)\.?:? )(\d{2,10}(?:-\d{1,10}){1,5})(?![\w-]|[.,]\d)"
)
HOTLINE = re.compile(
    r"(?i)((?<!\w)(?:call ?center|hotline|halo \w+|layanan)[: ]+)(1\d{2,4}(?:[ -]\d{3,4})?)(?![\w-]|[.,]\d)"
)
# The code of a post office at the end of an address: "Kab. Pasuruan 67161".
PLACES = (
    r"(?i:Jl|Jln|Jalan|Kec|Kecamatan|Kab|Kabupaten|Kota|Kel|Desa|Ds|Jakarta|Bandung|Surabaya|Semarang|Medan|Bekasi"
    r"|Tangerang|Bogor|Depok|Yogyakarta|Malang|Makassar|Denpasar|Jabar|Jateng|Jatim|Jawa|Banten|Bali|Sumatera|DIY|Riau"
    r"|Lampung|Kalimantan|Sulawesi|Indonesia)"
)
POST_CODE = re.compile(rf"((?<!\w){PLACES}(?!\w)[^\n]{{0,80}}?(?<=[a-zA-Z.,)]) )([1-9]\d{{4}})(?=\s*(?:$|[\n.,;)]))")
# "anak2" is "anak-anak", "bermacam2" is "bermacam-macam".
TWICE = re.compile(
    rf"{rules.CHAT_START}(?!(?:blok|lantai|kelas|level|part|python|versi|grup|group|kamar|gate|tahap|type|tipe|seri|html"
    r"|jilid|angka|nomor|page|file|image|photo|foto|video|vol|user|admin|test|item|step|bagian|gambar|tabel|soal|modul"
    r"|web|beta|alpha|windows|halaman|unit|kota|iphone|note|core|mode|post|link|room|team|season|episode|sesi|jalur)2)"
    r"([A-Z]?[a-z]{3,}[a-z])2(ny?a|an|ku|mu|lah|kan)?(?![\w@/=&_-]|\.\w)"
)
SHORT_TWICE = {
    "org": "orang",
    "ibu": "ibu",
    "apa": "apa",
    "tmn": "teman",
    "jln": "jalan",
    "ank": "anak",
    "brg": "barang",
}
# "tgl 27.12"
DOTTED_DAY = re.compile(r"(?i)(?<!\w)((?:tanggal|tgl\.?) )(0?[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])(?![\w/%-]|[.,]\d)")
# "BP 8307 TG" is a car. Regions have one or two letters, and "B 1200 KM" is a way.
PLATE = re.compile(
    r"(?<![\w/-])([ABDEFGHKLMNPRSTWZ]|A[ABDEG]|B[ABDEGHKLMNP]|D[A-EGHKLMNPRST]|E[ABD]|K[BHTU]|P[AB])"
    r"[ -]?(?!20[0-2]\d)(\d{3,4})[ -]?"
    r"(?!AC|RS|KM|KG|CC|ML|MM|CM|GB|MB|TB|KB|HP|VA|WH|RB|JT|MP|DPI|PCS|WIB|KWH|USD|IDR|PK|TV|AH|VDC|HZ|GR"
    r"|MAH)([A-Z]{2,3})(?![\w-])"
)
NAMED_PLATE = re.compile(
    r"(?i:((?<!\w)(?:plat|nopol|nomor polisi|no\.? polisi|bernopol"
    r"|TNKB)(?: nomor)?:? ))([A-Z]{1,2})[ -]?(\d{1,4})[ -]?([A-Z]{0,3})(?![\w-])"
)
ACCOUNT = re.compile(
    r"(?i)((?<!\w)(?:rek|rekening)\.?(?: (?:BCA|BRI|BNI|BSI|BTN|mandiri|no\.?"
    r"|nomor))?:? ?|(?<!\w)(?:BCA|BRI|BNI|BSI|BTN|mandiri):? )(\d{3,4}(?:[ -]\d{2,4}){2,4})(?![\w-]| \d)"
)
CODE = re.compile(
    r"(?i)((?<!\w)(?:invoice|faktur|pesanan|order|resi|tiket|booking|pelanggan|kontrak)(?: (?:no\.?"
    r"|nomor))?:? )(\d{6,8})(?<!000)"
    r"(?!\w|[.,]\d| (?:rupiah|orang|unit|buah))"
)
VOLTS = r"(?:1[,.]5|3|3[,.]3|3[,.]7|5|6|9|12|19|24|36|48|110|220|230|240|380|400)"
WORDS = (
    r"(?i:((?<!\w)(?:per|setengah|seperempat|tiga perempat|sekilo|satu|tiap|setiap|dalam|berapa|beberapa"
    r"|sekian|1/[24]|3/4) |[½¼¾] ?))"
)
# "/bln", "80x/mnt"
PER = {"bln": "bulan", "thn": "tahun", "th": "tahun", "hr": "hari", "mgg": "minggu", "mnt": "menit", "mlm": "malam"}
PER |= {
    "m2": "meter persegi",
    "m²": "meter persegi",
    **{w: w for w in ("sak", "dus", "pak", "pasang", "set", "karung")},
}
PER |= {"org": "orang", "dtk": "detik", "lbr": "lembar", "btl": "botol", "bks": "bungkus", "bh": "buah"}
CLASSES = {"IV": 4, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}
CAPITAL = r" ?(?=[A-Z])"
# Words before "ke 3" that make it "ketiga".
ORDERED = (
    r"(?i:vaksin|dosis|suntikan|hari|anak|ultah|ulang tahun|hut|minggu|bulan|tahun|semester|trimester|abad|episode"
    r"|juara"
    r"|menit|pertemuan|putaran|edisi|angkatan|periode|tahap|jilid|peringkat|urutan|posisi|babak|ronde|angsuran|cicilan"
    r"|kehamilan|istri|suami|generasi|gelombang)"
)
# How the text is written in one way before numbers are looked for.
WRITTEN = (
    # Titles before a name.
    (r"(?<!\w)KH(?:\. ?| )(?=[A-Z])", "Kiai Haji "),
    (rf"(?<!\w)H[jJ]\.{CAPITAL}", "Hajah "),
    (r"(?<!\w)Hj(?= [A-Z][a-z])", "Hajah"),
    (
        (
            r"(?:(?<=Bapak )|(?<=Pak )|(?<=Bpk )|(?<=Bpk\. )|(?<=Dr\. )|(?<=Drs\. )|(?<=Ir\. )|(?<=Prof\. )|(?<=Alm\. )"
            r"|(?<=Ust\. )|(?<=Ustadz )|(?<=Ustaz ))H\. ?(?=[A-Z][a-z])"
        ),
        "Haji ",
    ),
    (
        (
            r"(?:(?<=dan )|(?<=oleh )|(?<![\w.] )(?<!\w))H\. ?(?=(?:Ahmad|Achmad|Abdul|Abdullah|Ali|Umar|Usman|Hasan"
            r"|Husein|Ismail|Ibrahim|Mahmud|Mohamm?ad|Moh|Muhamm?ad|Muh|Mustafa|Yusuf|Syamsul|Zainal|Zainuddin|Agus|Bambang|Budi"
            r"|Joko|Slamet|Sutrisno|M\. [A-Z])(?!\w))"
        ),
        "Haji ",
    ),
    (rf"(?<!\w)[Uu]st\.{CAPITAL}", "Ustaz "),
    (rf"(?<!\w)Sdri\.?{CAPITAL}", "Saudari "),
    (rf"(?<!\w)Sdr{CAPITAL}", "Saudara "),
    (rf"(?<!\w)Tn\.{CAPITAL}", "Tuan "),
    (rf"(?<!\w)Ny\.{CAPITAL}", "Nyonya "),
    (rf"(?<!\w)Nn\.{CAPITAL}", "Nona "),
    (rf"(?<!\w)Alm\.{CAPITAL}", "Almarhum "),
    (rf"(?<!\w)Almh\.{CAPITAL}", "Almarhumah "),
    (rf"(?<!\w)Jend\.{CAPITAL}", "Jenderal "),
    (r"(?<!\w)Bpk\.?/ ?Ibu(?!\w)", "Bapak Ibu"),
    (r"(?<!\w)Bapak/ ?Ibu(?!\w)", "Bapak Ibu"),
    # Places.
    (r"(?<!\w)Jl(?= [A-Z])", "Jalan"),
    (r"(?<!\w)Gg(?= [A-Z])", "Gang"),
    (r"(?<!\w)Kec(?= [A-Z][a-z])", "Kecamatan"),
    (r"(?<!\w)Kab(?= [A-Z][a-z])", "Kabupaten"),
    (r"(?<!\w)Kel\.(?= (?:Bpk|Bapak|Pak|Ibu|Bu|Besar|Kecil|Alm|H\.))", "Keluarga"),
    (r"(?<!\w)Kel\. ?(?=\d{1,2}(?![\w:]|[.,]\d))", "Kelompok "),
    (rf"(?<!\w)Prov\.{CAPITAL}", "Provinsi "),
    (rf"(?<!\w)Dsn\.{CAPITAL}", "Dusun "),
    (rf"(?<!\w)Kp\.{CAPITAL}", "Kampung "),
    (rf"(?<!\w)Komp\.{CAPITAL}", "Kompleks "),
    (rf"(?<!\w)Perum\.{CAPITAL}", "Perumahan "),
    (rf"(?<!\w)Gd\.{CAPITAL}", "Gedung "),
    (rf"(?<!\w)Apt\.{CAPITAL}", "Apartemen "),
    (r"(?<!\w)Jkt(?!\w)", "Jakarta"),
    (r"(?<!\w)Bdg(?!\w)", "Bandung"),
    (r"(?<!\w)R\. ?(?=\d{1,3}(?![\w]|[.,]\d))", "Ruang "),
    (r"(?<!\w)([Bb])lok ([A-Z])/(?=\d)", r"\1lok \2 "),
    (r"(?<!\w)RT[. ]*(\d{1,3}) ?/ ?(\d{1,3})(?![\w/])", r"RT \1 RW \2"),
    # "LT 120 LB 90" and "KT 3 KM 2" of a house.
    (r"(?<!\w)L[Tt]\.?:? ?(?=\d+ ?(?:m2|m²|M2|,? ?/?L[Bb])|\d{3})", "luas tanah "),
    (r"(?<!\w)L[Bb]\.?:? ?(?=\d{2,4}(?![\w.])|\d{2,4} ?m[2²])", "luas bangunan "),
    (r"(?<!\w)(\d ?)KT(?=[ ,+/&]{1,3}(?:dan )?\d ?KM(?!\w))(?!\w)", r"\1kamar tidur"),
    (r"(?<=kamar tidur)([ ,+/&]{1,3}(?:dan )?\d ?)KM(?!\w)", r"\1kamar mandi"),
    (r"(?<!\w)KT:? ?(?=\d[ ,+/&]{1,3}KM:? ?\d(?![\w.]))", "kamar tidur "),
    (r"(?<=kamar tidur \d)([ ,+/&]{1,3})KM:? ?(?=\d)", r"\1kamar mandi "),
    # Short forms whose full stop is no end of the sentence.
    (r"(?<!\w)([Uu])k\. ?(?=[\dSMLX])", r"\1kuran "),
    (r"(?<!\w)([Kk])ec\. (?=\d)", r"\1ecepatan "),
    (r"(?<!\w)([Gg])br?\. ?(?=\d)", r"\1ambar "),
    (r"(?<!\w)([Ll])amp(?:\. ?|(?= ?:))(?=\d| ?:)", r"\1ampiran "),
    (r"(?<!\w)([Tt])ab\. ?(?=\d)", r"\1abel "),
    (r"(?<!\w)([Ee])xp\. (?=\d)", r"\1xp "),
    (r"(?<!\w)([Ee])st\. (?=(?:19|20)\d\d)", r"\1st "),
    (r"(?<!\w)([Pp])sl\. ?(?=\d)", r"\1asal "),
    (r"(?<!\w)([Tt])e?lp(?:\.(?=:? ?[\w(+])|(?!\w))", r"\1elepon"),
    (r"(?<!\w)th\.? (?=\d\d ?-?an(?!\w))", "tahun "),
    (r"(?<!\w)([Mm])ax\.? (?=\d)", r"\1aksimal "),
    (r"(?<!\w)[Kk]\.l\.(?= ?\d)", "kurang lebih"),
    (r"(?<!\w)a\.l\.(?=:? \w)", "antara lain"),
    (r"(?<!\w)u\.p\.(?=:? \w)", "untuk perhatian"),
    (r"(?<!\w)Hr/ ?[Tt]gl(?!\w)", "Hari, tanggal"),
    (r"(?<!\w)Yoh\.(?= \d)", "Yohanes"),
    (r"(?<!\w)Mat\.(?= \d+:)", "Matius"),
    (r"(?<!\w)Luk\.(?= \d+:)", "Lukas"),
    (r"(?<!\w)Mrk\.(?= \d+:)", "Markus"),
    (r"(?<!\w)Mzm\.(?= \d+)", "Mazmur"),
    (r"(?<!\w)(Q\.?S\.? ?[^\n\d.;]{2,25}?) ?(\d{1,3}) ?: ?(?=\d)", r"\1 \2 ayat "),
    (r"(?<!\w)(Q\.?S\.? ?[A-Z][^\n\d.;:]{2,25}?) ?: ?(?=\d{1,3}(?![\d:]))", r"\1 ayat "),
    (
        (
            r"(?<!\w)((?:UU|PP|Perpres|Perpu|Perppu|Permen\w*|Perda|Pergub|Perbup|Perwali|Keppres|Kepmen\w*|Inpres|PMK)"
            r"(?: RI)? (?:[Nn]o\.?|[Nn]omor) ?\d+)/(?=(?:19|20)\d\d(?![\w/]))"
        ),
        r"\1 tahun ",
    ),
    # Times and ranges.
    (r"(?<!\w)smp (?=jam|tgl|tanggal|besok|malam|sore|siang|pagi|sekarang|di |ke |\d)", "sampai "),
    (r"(?<=\d) ?[-–] (?=selesai(?!\w))", " sampai "),
    (r"(?<=\d )((?:pagi|siang|sore|malam) )[-–] (?=(?:jam |pukul )?\d)", r"\1sampai "),
    (r"(?<!\w)((?:[Kk]elas|[Kk]ls\.?) )(XII|XI|X|IX|VIII|VII|VI|IV)-(?=\d)", lambda m: f"{m[1]}{CLASSES[m[2]]} "),
    # Counts, money and sizes.
    (rf"(?<!\w)({ORDERED}) ke (?=\d{{1,3}}(?!\w|[.,]\d))", r"\1 ke-"),
    (r"(?<=\d) ?[xX] ?/ ?(?=(?:hari|hr|minggu|mgg|bulan|bln|menit|mnt|jam|tahun|thn)(?!\w))", " kali per "),
    (
        rf"(?<![kK][mM])/ ?({rules.either([*PER])})(?![\w/])",
        lambda m: f" per {PER[m[1]]}" if re.search(r"\w$", ahead(m.string, m.start())) else m[0],
    ),
    (r"(?<= per )(bln|thn|mgg|mnt|org|hr)(?!\w)", lambda m: PER[m[1]]),
    (
        (
            r"(?<![\w.,/-])(?<![Ll]ari )(?<![Rr]un )(?<!film )(?<!ideo )(?<!layar )(?<!lusi )(?<!TV )"
            r"(\d{1,3}(?:[.,]\d)?)k(?!\w|[-/]\w| (?:video|gold|run|uhd|hdr|resol|karat))"
        ),
        r"\1 ribu",
    ),
    (
        r"(?i)(?<!\w)((?:harga|jual|dijual|seharga|senilai|budget|omzet|modal|utang)[: ]+\d+(?:,\d+)?) ?M(?!\w)",
        r"\1 miliar",
    ),
    (r"(?<![\w.,])(\d+(?:,\d+)?) ?M(?= (?:nego|nett?|neg)(?!\w))", r"\1 miliar"),
    (r"(?<=\d)(?:rb|ribu)-an(?!\w)", " ribuan"),
    (r"(?<=\d) ?jt-an(?!\w)", " jutaan"),
    (r"(?<=\d )[kK]w(?= (?:padi|beras|gabah|jagung|cabai|bawang|pupuk|kopi|kentang))", "kuintal"),
    (r"(?<=\d )tab\.?(?= (?:tiap|per|sehari|se)|$|[,\n])", "tablet"),
    (r"(?<=\d) ?inch(?!\w)", " inci"),
    (r"(?:(?<=[A-Z]\d)|(?<=\dkg)|(?<=\dgr)) [xX×] ?(?=\d)", " kali "),
    (r"(?<=\d )(kg|gr|g|ml|cm|m|L|ltr|liter|pcs) ?[xX×] ?(?=\d)", r"\1 kali "),
    # "iPhone 11 128GB"
    (r"(?<=[A-Za-z] )(\d{1,2}) (?=\d{3} ?[GT]B(?!\w))", r"\1, "),
    (r"(?<!\w)([Ee])xt\. ?(?=\d)", r"\1xt "),
    (r"(?i)((?<!\w)(?:angkatan|tahun|thn|lulusan) )['’](?=\d\d(?!\d))", r"\1"),
    (r"(?<!\w)(HB|PB) (X|IX|VIII|VII|XII|XI)(?!\w)", lambda m: f"{m[1]} {CLASSES[m[2]]}"),
    (r"(?<!\w)(\dG)/(?=\dG(?!\w))", r"\1 "),
    (r"(?i)((?<!\w)(?:ipk|ips|nem|toefl|ph|rating)(?: \w+)?:? \d)\.(?=\d{1,2}(?!\d|[.,]\d))", r"\1,"),
    (r"(?<!\w)(TD:? \d{2,3})/(?=\d{2,3}(?!\d))", r"\1 per "),
    # "dr rumah" is "dari rumah", but "dr Budi" may be a doctor.
    (rf"{rules.CHAT_START}dr(?= [a-z\d])", "dari"),
    (rf"{rules.CHAT_START}(?<!kurang )(?<!lebih )(?<!nggak )(?<!gak )pd(?= (?!banget|bgt|aja|sekali)[\w])", "pada"),
    (r"(?<!\w)[Yy][Tt][Hh](?:\.|(?= [A-Z]))", "Yang terhormat"),
    (r"(?<!\w)([Bb])pk\.?(?= [A-Z])", r"\1apak"),
    (rf"{rules.CHAT_START}([Jj])ln(?=\.? [A-Z])\.?", r"\1alan"),
    (rf"{rules.CHAT_START}jln(?= [a-z])", "jalan"),
    (rf"{rules.CHAT_START}bpk{rules.CHAT_END}", "bapak"),
    # "Dg 02" may be a name of a thing.
    (rf"{rules.CHAT_START}dg{rules.CHAT_END}", "dengan"),
    rules.chat(CHAT),
    (rf"(?<!\d ){rules.chat(CHAT_WORDS)[0]}", rules.chat(CHAT_WORDS)[1]),
    (r"(?<!\w)([Hh])r (?=(?:ini|itu|libur|kerja|raya|Senin|Selasa|Rabu|Kamis|Jumat|Sabtu|Minggu)(?!\w))", r"\1ari "),
    (
        (
            r"(?<!\w)([Hh])ub\.?(?=:? ?(?:\(?0\d|\+?62|nol |plus |[Ww][Aa](?!\w)|[Kk]ami|[Ss]aya|[Nn]o(?:mor|\.)"
            r"|[Aa]dmin|CS|[Tt]elp|[Bb]apak|[Ii]bu))"
        ),
        r"\1ubungi",
    ),
    (r"(?<!\w)([Rr])ek\.?(?=:? (?:BCA|BRI|BNI|BSI|BTN|[Mm]andiri|bank|saya|aku|gue|ini|\d))", r"\1ekening"),
    (r"(?<!\w)([Nn])o\.? [Rr]ek(?:ening|\.|(?!\w))", r"\1omor rekening"),
    (r"(?<!\w)([Mm])aks (?=\d)", r"\1aksimal "),
    (r"(?<!\w)([Mm])in (?=\d)", r"\1inimal "),
    (r"(?<![\w/])a/n(?![\w/])", "atas nama"),
    (r"(?<![\w/])u/ ?(?=\w)", "untuk "),
    (r"(?<!\w)([Dd])ll(?![\w.])", r"\1an lain-lain"),
    (r"(?<!\w)([Dd])sb(?![\w.])", r"\1an sebagainya"),
    (r"(?<!\w)([Dd])st(?![\w.])", r"\1an seterusnya"),
    (r"(?<!\w)([Dd])kk(?![\w.])", r"\1an kawan-kawan"),
    # "@25rb", "@ 12 pcs"
    (
        (
            r"(?<![\w.])@ ?(?=(?:Rp\.? ?)?\d[\d.,]*(?: ?(?:rb|ribu|k|K|jt|juta|pcs|orang|kg|gr|gram|ml|buah"
            r"|lembar))?(?:[\s,;!?)/]|\.(?!\w)|$))"
        ),
        "masing-masing ",
    ),
    # Rooms, streets, pages.
    (r"(?<![\w])(?<!\d )[Ll][Tt] ?(?=\d{1,2}(?!\w|[.,]\d))", "lantai "),
    (r"(?<!\w)([Hh])al (?=\d{1,3}(?!\d))", r"\1alaman "),
    (r"(?<!\w)([Hh])lm (?=\d)", r"\1alaman "),
    (r"(?<!\w)Kav\. ?(?=\w)", "Kaveling "),
    (r"(?<!\w)([Kk])ls\.? (?=\d|[XVI])", r"\1elas "),
    (r"(?<!\w)([Ss])em\. (?=\d)", r"\1emester "),
    (r"(?<!\w)([Gg])ol\. (?=[Dd]arah)", r"\1olongan "),
    # Units after a word, after a number with zeros, and short words after a number.
    (rf"{WORDS}[kK]g(?![\w/²])", r"\1kilogram"),
    (rf"{WORDS}[kK]m(?![\w/²]| ?\d)", r"\1kilometer"),
    (rf"{WORDS}m[²2](?![\w/])", r"\1meter persegi"),
    (rf"{WORDS}[kK][wW]h(?![\w/])", r"\1kilowatt-jam"),
    (r"(?<=[½¼¾])(?=kilo)", " "),
    (r"(?<![\w.,])(0\d{2,}) ?[kK][wW]h(?![\w/])", r"\1 kilowatt-jam"),
    (r"(?<![\w.,])(0\d{2,}) ?m[³3](?![\w/])", r"\1 meter kubik"),
    (r"(?<=\d) ?°(?! ?[CFKLSBTUR\d])(?!\w)", " derajat"),
    (r"(?<=\d) ?(?:rpm|RPM)(?!\w)", " rotasi per menit"),
    (r"(?<=\d )bks(?!\w)", "bungkus"),
    (r"(?<=\d )lbr(?!\w)", "lembar"),
    (r"(?<=\d )jm(?!\w)", "jam"),
    (rf"(?<![\w.,/-])({VOLTS}) ?[vV] ?[/,]? ?(\d{{1,2}}(?:[.,]\d)?) ?A(?!\w)", r"\1 volt \2 ampere"),
    (rf"(?<![\w.,/-])({VOLTS})v(?!\w)", r"\1 volt"),
    # Signs, and a name of a player or a page: "Joker123".
    (r"(?<![\w./@#:&_=-])([A-Za-z]{3,})123(?![\w./@-])", r"\1 satu dua tiga"),
    (r"(?<![\w:.,])(\d) : (\d)(?=\s*(?:[,.;!?)](?!\d)|$))", r"\1 banding \2"),
    (r"(?<![\w+#.-])(AB|[AB0O]|Rh|RH)\+\+\+(?![\w+])", r"\1 plus plus plus"),
    (r"(?<![\w+#.-])(AB|[AB0O]|Rh|RH)\+\+(?![\w+])", r"\1 plus plus"),
    (r"(?<![\w+#.-])(AB|[ABO]|Rh|RH)\+(?![\w+])", r"\1 plus"),
    (rules.TIMES, "kali "),
    (r"(?<=\d) ?×(?!\w| ?\d)", " kali"),
)


class Rules(rules.Rules):
    def __init__(self, language: Language) -> None:
        super().__init__(language)
        self.written = rules.written(WRITTEN)

    def prepare(self, text: str) -> str:
        text = BACKSLASH.sub(r"\1/\2", self._ratios(text))
        return self._everyday(text.replace("\u00a0", " ").replace("\u202f", " "))

    def _everyday(self, text: str) -> str:
        """Short forms, days, codes and units as people type them."""
        language = self.language
        text = rules.dialled(language, rules.english_dates(language, rules.dashed_dates(text)), "bintang", "pagar")
        text = NAMED_PLATE.sub(lambda m: f"{m[1]}{m[2]} {rules.spelled(language, m[3])} {m[4]}".rstrip(), text)
        text = PLATE.sub(lambda m: f"{m[1]} {rules.spelled(language, m[2])} {m[3]}", text)
        text = ACCOUNT.sub(lambda m: m[1] + rules.spelled(language, m[2]), text)
        text = CODE.sub(lambda m: m[1] + rules.spelled(language, m[2]), text)
        text = LETTERED.sub(lambda m: rules.spelled(language, m[0]), text)
        text = PHONE.sub(self._phone, text)
        text = ABROAD.sub(lambda m: f"plus {rules.spelled(language, f'{m[1]} {m[2]}')} ".rstrip(), text)
        text = BANK.sub(lambda m: m[1] + rules.spelled(language, m[2]), text)
        text = HOTLINE.sub(lambda m: m[1] + rules.spelled(language, m[2]), text)
        text = POST_CODE.sub(lambda m: m[1] + rules.spelled(language, m[2]), text)
        text = TWICE.sub(self._twice, text)
        text = re.sub(rf"{rules.CHAT_START}({'|'.join(SHORT_TWICE)})2(?!\w)", self._short_twice, text)
        text = DAY_LIST.sub(lambda m: re.sub(rf"(?<!\w)(?:{DAY})(?!\w)", lambda d: DAYS[d[0]], m[0]), text)
        text = DAY_ALONE.sub(lambda m: DAYS[m[1] or m[2]], text)
        text = RANGE_MONTH.sub(lambda m: f"{int(m[1])} sampai {int(m[2])} {MONTHS.get(m[3], m[3])}", text)
        text = MONTH_SPAN.sub(self._month_span, text)
        text = MONTH_YEAR.sub(lambda m: f"{m[1]}{language.months[int(m[2]) - 1]} {m[3]}", text)
        text = SHORT_MONTH.sub(lambda m: f"{int(m[1])} {MONTHS[m[2]]}", text)
        text = LONE_MONTH.sub(self._lone_month, text)
        text = TWO_DAYS.sub(self._two_days, text)
        for dated in (DOTTED_DAY, WEEKDAY_DATE):
            text = dated.sub(lambda m: f"{m[1]}{int(m[2])} {language.months[int(m[3]) - 1]}", text)
        text = DAY_SPAN.sub(lambda m: f"{DAYS[m[1].title()]} sampai {DAYS.get(m[2].title(), m[2])}", text)
        text = HOURS.sub(r"\1 sampai ", text)
        text = CLOCKED.sub(self._clocked, text)
        return self.written(text)

    def _phone(self, found: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", found[0])
        return rules.spelled(self.language, found[0]) if 9 <= len(digits) <= 13 else found[0]

    def _two_days(self, found: re.Match[str]) -> str:
        one, first, sign, two, second = found.groups()
        if max(int(one), int(two)) < 13 and not DAY_WORD.search(ahead(found.string, found.start())):
            return found[0]
        months = self.language.months
        sign = " sampai " if sign.strip() in "-–" else sign
        return f"{int(one)} {months[int(first) - 1]}{sign}{int(two)} {months[int(second) - 1]}"

    @staticmethod
    def _twice(found: re.Match[str]) -> str:
        word, tail = found[1], found[2] or ""
        if word[0].isupper() and not re.search(r"(?:^|[.!?:\n\"(])\s*$", ahead(found.string, found.start())):
            # "Capcut2" is a name.
            return found[0]
        prefix = re.match(r"(?i)ber(?=\w{4})|(?:ke|di)(?=mana$)", word)
        again = word[prefix.end() :] if prefix else word.lower()
        return f"{word}-{again}{tail}"

    @staticmethod
    def _short_twice(found: re.Match[str]) -> str:
        return f"{SHORT_TWICE[found[1]]}-{SHORT_TWICE[found[1]]}"

    @staticmethod
    def _month_span(found: re.Match[str]) -> str:
        one, sign, two = found.groups()
        if one not in MONTHS and two not in MONTHS:
            return found[0]
        sign = " sampai " if sign.strip() in "-–" else sign
        return f"{MONTHS.get(one, one)}{sign}{MONTHS.get(two, two)}"

    @staticmethod
    def _lone_month(found: re.Match[str]) -> str:
        if not (found[1] or found["year"]):
            return found[0]
        return f"{found[1] or ''}{MONTHS[found[2]]}{(found['year'] or '').replace(chr(39), '')}"

    @staticmethod
    def _clocked(found: re.Match[str]) -> str:
        """Write "8.30" as "8:30" where a word tells that it is a time."""
        text = found.string
        if not (found["to"] or HOUR_WORD.search(ahead(text, found.start())) or OPENS.match(text, found.end())):
            return found[0]
        return f"{found[1]}:{found[2]}" + (found["to"] or "").replace(".", ":").replace("s/d:", "s/d")

    @staticmethod
    def _ratios(text: str) -> str:
        out, at, verse = [], 0, -1
        for m in RATIO.finditer(text):
            # "Kejadian 1:1 dan 1:2": the second verse follows the first one.
            if NAMED.search(ahead(text, m.start())) or (verse >= 0 and LIST.fullmatch(text, verse, m.start())):
                verse = m.end()
                continue
            out += [text[at : m.start()], f"{m[1]} banding {m[2]}"]
            at = m.end()
        return "".join([*out, text[at:]])

    def fixed(self, text: str) -> list[Found]:
        out = []
        for m in HMS.finditer(text):
            before = ahead(text, m.start())
            hours, minutes, seconds = (int(part) for part in m.groups())
            clock = CLOCK.search(before) or DATED.search(before) or ZONE.match(text, m.end())
            if not clock and not hours and minutes + seconds:
                # "00:02:27" of a video is two minutes and twenty-seven seconds.
                parts = ((minutes, "menit"), (seconds, "detik"))
                out.append(Found(m.start(), m.end(), None, " ".join(f"{self._say(n)} {w}" for n, w in parts if n)))
                continue
            if hours > 23 or not clock:
                # "1:11:35" may be a time of the day or the time of a race: it is read as before.
                continue
            said = self._say(hours)
            if minutes:
                said += f" lewat {self._say(minutes)} menit"
            if seconds:
                said += f"{'' if minutes else ' lewat'} {self._say(seconds)} detik"
            out.append(Found(m.start(), m.end(), None, said))
        return out

    def _say(self, number: int) -> str:
        return self.language.say(self.language.first, number) or str(number)
