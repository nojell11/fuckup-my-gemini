# Fact Ledger - 5 Editorial Motion Showcase Examples

> Status policy: a row counts as verified only when its Status is exactly `terverifikasi` AND its Source cell contains an http(s) URL (`check_script.py --final` enforces this). Everything else blocks a final render. Rows for demos 02, 04 and 05 were checked against the full source pages on 28 Nov 2026 and all factual corrections were applied to those three demos in v11; demos 01 and 03 are still unchecked (see audit notes below).

## 01. Tulip Mania (`01_tulip_mania.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| 1636, 1637, 3 Februari 1637 (Haarlem), Mei 1637 | Sejarah Tulip Mania (perlu verifikasi arsip primer Belanda) | perlu verifikasi |
| 15, 450, 5.200, 50 gulden, 99 persen, 12 minggu | Literatur ekonomi Tulip Mania (perlu verifikasi) | perlu verifikasi |
| Semper Augustus, Amsterdam, Haarlem | Nama kultivar & kota historis (perlu verifikasi) | perlu verifikasi |

## 02. Apollo 11 AGC (`02_apollo_11_code.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| Alarm 1202 (executive overflow, komputer diminta mengerjakan terlalu banyak hal sekaligus) dan alarm 1201 muncul saat Eagle turun | https://www.nasa.gov/wp-content/uploads/static/history/SP-350/ch-11-4.html (NASA SP-350, bab 11) | terverifikasi |
| Houston memanggil 30 detik sisa bahan bakar tepat sebelum kontak, dan mesin turun Eagle mendarat dengan sisa bahan bakar tinggal beberapa detik | https://www.nasa.gov/wp-content/uploads/static/history/SP-350/ch-11-4.html (NASA SP-350, bab 11) | terverifikasi |
| Alarm 1202 terjadi saat tujuh core set Executive penuh oleh pekerjaan data radar rendezvous yang berulang. Setiap alarm membuat komputer restart dan hanya menjalankan ulang pekerjaan penting seperti mengarahkan mesin turun dan menjalankan DSKY | https://www.nasa.gov/wp-content/uploads/static/history/alsj/a11/a11.1201-pa.html (NASA, Apollo 11 Lunar Surface Journal, catatan insinyur MIT Peter Adler) | terverifikasi |
| Block II (AGC Block II): 36.864 kata 16 bit memori tetap (sekitar 72 KB ROM / memori program), 2.048 kata memori terhapus (sekitar 4 KB RAM), berat 70,1 pound (sekitar 32 kg), clock satu megahertz (1.0 MHz), berupa core rope untuk memori tetap | https://www.nasa.gov/wp-content/uploads/static/history/computers/Ch2-5.html (NASA, Computers in Spaceflight, bab 2) dan https://www.nasa.gov/wp-content/uploads/static/history/alsj/a11/a11.1201-pa.html | terverifikasi |
| Margaret Hamilton memimpin tim perangkat lunak terbang Apollo di MIT Instrumentation Laboratory. Beberapa menit sebelum Eagle mendarat pada 20 Juli 1969, alarm muncul karena komputer kelebihan beban, dan perangkat lunak berprioritasnya membuang pekerjaan prioritas rendah serta menjaga fungsi pendaratan | https://cacm.acm.org/news/in-memoriam-margaret-hamilton-1936-2026/ (CACM, 17 Nov 2026) | terverifikasi |
| Laut Ketenangan sebagai lokasi pendaratan (NASA SP-350 hanya menyebut Tranquility Base) | perlu halaman misi Apollo 11 dari NASA | perlu verifikasi |
| LM-5 dan nama Priority Executive (sumber memakai istilah executive dan priority scheduling) | perlu dokumen NASA atau MIT | perlu verifikasi |
| Memori tetap dianyam dengan tangan (`HAND-WOVEN COPPER CORE ROPE ROM`) | perlu sumber NASA atau MIT (sumber yang dibaca hanya menyebut core rope sulit dibuat) | perlu verifikasi |
| Register DSKY & label blueprint/HUD (`06`, `68`, `64`, `+42800`, `-00075`, `+00124`, `01`, `11`, `17`, `099`, `5081`, `20:17 UTC`, `PGNS`, `DSKY INTERFACE`, `UPLINK ACTY`, `TEMP`, `GIMBAL LOCK`, `STBY`, `PROG`, `RESTART`, `TRACKER`, `COMP ACTY`, `VERB`, `NOUN`, `MEMORY SPEC COMPARISON`, `MODERN SMARTWATCH`, `GIGABYTES`, `WEIGHT`, `DESCENT`, `POWERED DESCENT`, `RADAR LOAD`, `OVERFLOW`, `SYSTEM WARNING`, `COCKPIT ALERT`, `PROGRAM ALARM`, `LUMINARY`, `LANDING RADAR`, `THRUST`, `ATTITUDE STABILIZATION`, `RENDEZVOUS RADAR SPAM`, `DROPPED`, `ACTIVE`, `CONTACT LIGHT`, `MISSION CONTROL`, `RECOVERED`) | Properti dekorasi layar DSKY, kartu punch-card, dan HUD | properti ilustratif |

## 03. Pencurian Mona Lisa (`03_mona_lisa_heist.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| 21 Agustus 1911, 28 jam, Desember 1913, 2 tahun | Arsip pemberitaan pencurian Louvre 1911 (perlu verifikasi) | perlu verifikasi |
| Vincenzo Peruggia, Salon Carre, Musee du Louvre, Florence, Italia | Catatan kasus pencurian Mona Lisa (perlu verifikasi) | perlu verifikasi |
| Jam `07:15`, `11:15`, nomor berkas `200` | Properti visual jam & berkas polisi | properti ilustratif |

## 04. Blockbuster vs Netflix (`04_blockbuster_netflix.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| Pada awal 2000 (Early 2000) di Renaissance Tower, Dallas, Texas, Reed Hastings dan Marc Randolph menawarkan Netflix ke Blockbuster seharga $50 juta ($50,000,000, $50M). CEO Blockbuster John Antioco menolak (declined). Saat itu Blockbuster punya hampir 9.000 toko (9,000) | https://www.marketplace.org/story/2020/09/08/ceo-reed-hastings-on-how-netflix-beat-blockbuster (kutipan buku Hastings, No Rules Rules) | terverifikasi |
| Pada 2000 denda telat Blockbuster hampir $800 juta ($800M), sekitar 16 persen pendapatan | https://www.nbcnews.com/id/wbna39332696 (AP via NBC News, 23 Sep 2010) | terverifikasi |
| Jumlah toko Blockbuster memuncak di 9.100 (9,100) pada 2004 | https://www.nbcnews.com/id/wbna39332696 (AP via NBC News, 23 Sep 2010) | terverifikasi |
| Blockbuster masuk perlindungan kebangkrutan Chapter 11 pada Kamis 23 September 2010 (Sep 23, 2010) | https://www.nbcnews.com/id/wbna39332696 (AP via NBC News, 23 Sep 2010) | terverifikasi |
| Netflix mulai streaming pada 2007 | perlu siaran pers Netflix Januari 2007 | perlu verifikasi |
| Netflix sudah tiga tahun streaming saat Blockbuster bangkrut (turunan dari baris di atas) | bergantung pada baris di atas | perlu verifikasi |
| `CONFIDENTIAL`, `ACQUISITION TERM SHEET`, `PROPOSED SALE`, `DATE`, `LOCATION`, `BUYER`, `TARGET COMPANY`, `FORMAT`, `SECTION 1.0`, `VALUATION OFFER`, `MEETING OUTCOME`, `DECLINED`, `NETFLIX ACQUISITION PITCH`, `CH 03`, `SP MODE`, `VHS HI-FI`, `DVD BY MAIL`, `FIRST CLASS MAIL`, `NO LATE FEES`, `STORES`, `ENVELOPE`, `LATE FEE REVENUE`, `BUSINESS MODEL CLASH`, `PEAK STORE COUNT`, `STREAMING LAUNCH`, `ONLINE VIDEO ERA`, `YEAR`, `FILED`, `STARTED`, `MARKET RACE`, `PENDAPATAN BERBALIK`, `BLUE`, `RED`, `REW` | Properti visual dokumen, VCR HUD, grafik, dan UI | properti ilustratif |

## 05. Voyager Golden Record (`05_voyager_golden_record.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| Voyager 1 dan Voyager 2 diluncurkan pada 1977, masing-masing membawa piringan tembaga berlapis emas berdiameter 12 inci (30 cm, dua piringan identik) | https://science.nasa.gov/mission/voyager/voyager-golden-record-overview/ (NASA) dan https://www.loc.gov/item/cosmos000115/ (Library of Congress) | terverifikasi |
| Isi piringan: 115 gambar (115 images), suara alam (sounds of Earth), musik berdurasi 90 menit (90 minutes of music), dan salam lisan dalam 55 bahasa (55 languages) | https://science.nasa.gov/mission/voyager/golden-record-contents/ (NASA) | terverifikasi |
| Salam dalam 55 bahasa termasuk bahasa Indonesia | https://science.nasa.gov/mission/voyager/golden-record-contents/ (NASA) dan https://www.un.org/ungifts/golden-record-sounds-earth (PBB) | terverifikasi |
| Sampul piringan memuat peta posisi Matahari (Sol) relatif terhadap 14 pulsar | https://en.wikipedia.org/wiki/Voyager_Golden_Record (kandidat, perlu sumber primer NASA/JPL) | perlu verifikasi |
| Voyager 1 mencapai 16,094 miliar mil (16 miliar mil / 16,094,000,000 miles, 25,902 miliar kilometer) atau satu hari cahaya (one light-day) dari Bumi pada 18 November 2026 (Nov 2026) | https://www.nasa.gov/news-release/nasas-voyager-1-makes-history-reaching-one-light-day-from-earth/ (NASA, 19 Nov 2026) | terverifikasi |
| Kutipan Carl Sagan (verbatim bahasa Inggris): "The spacecraft will be encountered and the record played only if there are advanced spacefaring civilizations in interstellar space. But the launching of this bottle into the cosmic ocean says something very hopeful about life on this planet." | https://science.nasa.gov/mission/voyager/golden-record-contents/ (NASA) | terverifikasi |
| `VOYAGER`, `GOLDEN PHONOGRAPH RECORD`, `NASA`, `JPL`, `SIDE A`, `GROOVE 01-03`, `VOICES OF EARTH`, `MUSIC OF EARTH`, `GOLDEN ARCHIVE`, `BACH`, `MOZART`, `CHUCK BERRY`, `INSIDE THE ETCHED GROOVES`, `GALACTIC PULSARS`, `BINARY MAP`, `PULSAR MAP`, `PALE BLUE DOT`, `EARTH`, `INTERSTELLAR SPACE`, `MILES`, `LIGHT`, `STILL SAILING` | Properti visual piringan, telemetri, dan label arsip | properti ilustratif |

## Catatan Audit Tersisa (bukan bagian demo mana pun)
Bagian ini sengaja berjudul tanpa nomor supaya checker tidak mencocokkannya ke demo. Semua 13 koreksi untuk Demo 02, 04, dan 05 telah diterapkan pada v11. Berikut item audit yang masih perlu sumber primer dan/atau perbaikan sebelum `--final` pada Demo 01 dan 03:

- **Audit Demo 01 (`01_tulip_mania.html`) — belum diverifikasi sumber primer:**
  - Perlu sumber sejarah ekonomi primer/akademik (mis. Anne Goldgar *Tulipmania*, Peter Garber *Famous First Bubbles*, atau arsip kota Haarlem/Amsterdam) untuk angka puncak `5.200 gulden` (*Semper Augustus* di Amsterdam, Feb 1637), tanggal lelang `3 Februari 1637` di Haarlem tanpa penawar, penurunan `12 minggu` ke `50 gulden` (`-99%`), serta pembekuan kontrak oleh pengadilan Belanda pada `Mei 1637`.
  - Perlu verifikasi atau penandaan ilustratif pada tangga perbandingan barter Adegan 0 (`1 cart of grain`, `4 oxen`, `1 Amsterdam canal house`) yang sering berasal dari pamflet satir 1637, bukan transaksi tercatat tunggal.
- **Audit Demo 03 (`03_mona_lisa_heist.html`) — belum diverifikasi sumber primer + temuan koreksi awal:**
  - **Koreksi faktual material lukisan:** Narasi Adegan 2 menyebut `"keluar membawa kanvasnya"`, padahal *Mona Lisa* dilukis di atas **panel kayu poplar**, bukan kanvas. Ganti `"kanvasnya"` ke `"panel lukisannya"` atau `"lukisannya"` saat mengaudit Demo 03.
  - **Label arsip sintetis di berkas polisi:** Adegan 3 menampilkan `DOSSIER N° 1911-409`, `PRINT #04-A`, dan kutipan berkas `"Suspect fitted the glass case in 1910; knew all 4 wall hooks."` — hapus nomor berkas/kutipan rekaan tersebut atau ganti dengan label netral sesuai aturan Fact Ledger.
  - Perlu sumber arsip primer (arsip Musée du Louvre, koran Paris Agustus 1911, berkas persidangan Florence Desember 1913) untuk tanggal `21 Agustus 1911`, jeda `28 jam`, jam keluar `07:30 AM`, detail persembunyian semalam di lemari tangga, pemasangan kotak kaca `1910`, dan penangkapan Vincenzo Peruggia di Florence pada `Desember 1913`.
