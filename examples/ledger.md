# Fact Ledger — 5 Editorial Motion Showcase Examples

> Status policy: a row counts as verified only when its Status is exactly `terverifikasi` AND its Source cell contains an http(s) URL (`check_script.py --final` enforces this). Everything else blocks a final render. Rows for demos 02 and 04 were checked against the sources shown on 28 Nov 2026; demos 01, 03 and 05 are still unchecked.

## 01. Tulip Mania (`01_tulip_mania.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| 1636, 1637, 3 Februari 1637 (Haarlem), Mei 1637 | Sejarah Tulip Mania (perlu verifikasi arsip primer Belanda) | perlu verifikasi |
| 15, 450, 5.200, 50 gulden, 99 persen, 12 minggu | Literatur ekonomi Tulip Mania (perlu verifikasi) | perlu verifikasi |
| Semper Augustus, Amsterdam, Haarlem | Nama kultivar & kota historis (perlu verifikasi) | perlu verifikasi |

## 02. Apollo 11 AGC (`02_apollo_11_code.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| Alarm 1202 (executive overflow) dan alarm 1201 muncul saat pendaratan Apollo 11 | https://www.nasa.gov/wp-content/uploads/static/history/SP-350/ch-11-4.html (NASA SP-350, bab 11) | terverifikasi |
| Houston memanggil 30 detik sisa bahan bakar menjelang kontak, dan Eagle mendarat dengan sisa bahan bakar tinggal beberapa detik | https://www.nasa.gov/wp-content/uploads/static/history/SP-350/ch-11-4.html (NASA SP-350, bab 11) | terverifikasi |
| Pemicu alarm: pekerjaan data radar rendezvous akibat saklar radar salah setel memenuhi Executive. Setiap alarm membuat komputer restart dan hanya menjalankan ulang pekerjaan penting | https://www.nasa.gov/wp-content/uploads/static/history/alsj/a11/a11.1201-pa.html (NASA, Apollo 11 Lunar Surface Journal) | terverifikasi |
| Block II: 36K kata memori tetap (sekitar 72 KB, konversi 16 bit per kata), 2K kata memori terhapus (sekitar 4 KB), berat 70,1 lb (sekitar 32 kg) | https://www.nasa.gov/wp-content/uploads/static/history/computers/Ch2-5.html (NASA, sejarah komputer, bab 2-5) | terverifikasi |
| Margaret Hamilton memimpin tim perangkat lunak terbang Apollo; perangkat lunak berprioritasnya membuang pekerjaan prioritas rendah saat overload | https://cacm.acm.org/news/in-memoriam-margaret-hamilton-1936-2026/ (CACM) | terverifikasi |
| Alarm muncul beberapa menit sebelum Eagle mendarat pada 20 Juli 1969 | https://cacm.acm.org/news/in-memoriam-margaret-hamilton-1936-2026/ (CACM) | terverifikasi |
| Laut Ketenangan sebagai lokasi pendaratan | perlu halaman misi Apollo 11 dari NASA | perlu verifikasi |
| MIT Instrumentation Laboratory, Priority Executive, LM-5, AGC Block II, DSKY | perlu dokumen NASA atau MIT | perlu verifikasi |
| Memori tetap berupa core rope yang dianyam tangan | perlu sumber NASA atau MIT | perlu verifikasi |
| Register DSKY (`06`, `68`, `64`, `+42800`, `-00075`, `+00124`, `01`, `11`, `17`, `099`, `5081`) | Dekorasi layar DSKY / kartu punch-card | properti ilustratif |

## 03. Pencurian Mona Lisa (`03_mona_lisa_heist.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| 21 Agustus 1911, 28 jam, Desember 1913, 2 tahun | Arsip pemberitaan pencurian Louvre 1911 (perlu verifikasi) | perlu verifikasi |
| Vincenzo Peruggia, Salon Carré, Musée du Louvre, Florence, Italia | Catatan kasus pencurian Mona Lisa (perlu verifikasi) | perlu verifikasi |
| Jam `07:15`, `11:15`, nomor berkas `200` | Properti visual jam & berkas polisi | properti ilustratif |

## 04. Blockbuster vs Netflix (`04_blockbuster_netflix.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| Pada 2000 di Dallas, Reed Hastings dan Marc Randolph menawarkan Netflix ke Blockbuster seharga $50 juta ($50,000,000), dan Blockbuster menolak | https://www.marketplace.org/story/2020/09/08/ceo-reed-hastings-on-how-netflix-beat-blockbuster (kutipan buku Hastings) | terverifikasi |
| Pada 2000 denda telat Blockbuster hampir $800 juta ($800M), sekitar 16 persen pendapatan | https://www.nbcnews.com/id/wbna39332696 (NBC News, 23 Sep 2010) | terverifikasi |
| Blockbuster punya sekitar 9.000 toko (9,000) pada puncaknya tahun 2004 | https://www.mentalfloss.com/culture/business/15-fast-forward-facts-about-blockbuster-video (Mental Floss) | terverifikasi |
| Blockbuster mengajukan Chapter 11 pada 23 September 2010 | kandidat https://en.wikipedia.org/wiki/Blockbuster_(retailer); perlu dokumen primer (SEC atau pengadilan) | perlu verifikasi |
| Netflix mulai streaming pada 2007 | perlu siaran pers Netflix Januari 2007 | perlu verifikasi |
| Netflix sudah tiga tahun streaming saat Blockbuster bangkrut (turunan dari dua baris di atas) | bergantung pada dua baris di atas | perlu verifikasi |
| `CONFIDENTIAL • ACQUISITION TERM SHEET`, `SECTION 1.0`, `CH 03`, `SP MODE`, `DVD BY MAIL`, `NO LATE FEES` | Properti visual dokumen dan UI | properti ilustratif |

## 05. Voyager Golden Record (`05_voyager_golden_record.html`)
| Teks / Klaim | Sumber | Status |
|---|---|---|
| 1977, Voyager 1, piringan tembaga berlapis emas 30 cm | NASA JPL Voyager Mission (perlu verifikasi) | perlu verifikasi |
| 90 menit musik, 55 bahasa (termasuk Indonesia), peta 14 pulsar, 15 miliar mil, 22 jam cahaya | NASA JPL Golden Record & Mission Status (perlu verifikasi jarak terbaru) | perlu verifikasi |
| Kutipan Carl Sagan: `"A bottle cast into the cosmic ocean."` | *Murmurs of Earth* (1978), Carl Sagan (perlu verifikasi kutipan kata per kata) | perlu verifikasi |

## Koreksi yang harus diterapkan ke demo (bukan bagian demo mana pun)
Bagian ini sengaja berjudul tanpa nomor supaya checker tidak mencocokkannya ke demo. Hapus setiap butir setelah demo diperbaiki.

- Demo 02, DSKY: teks 0.043 MHz bertentangan dengan NASA (clock 1 MHz) dan Wikipedia (kristal 2,048 MHz). Hapus.
- Demo 02, narasi adegan 0: Radar mulai menghabiskannya mengesankan radar menghabiskan memori 72 KB. Sumber NASA: Executive kehabisan core set dan area VAC (memori terhapus) karena pekerjaan radar yang salah setel. Ganti dengan: Komputer pendarat cuma punya sekitar 72 kilobyte memori program. Lalu radar yang salah setel membanjirinya dengan pekerjaan.
- Demo 02, plane 72 KB ROM dengan sub RADAR DATA LOAD: ubah tag menjadi AGC BLOCK II dan sub menjadi RADAR RENDEZVOUS, atau hapus plane.
- Demo 04, semua teks September 2000 (narasi adegan 0, tape-strip REED HASTINGS, HUD SEP 2000, term sheet, summary): Hastings menulis early 2000 sedangkan Randolph menyebut September 2000. Ganti ke 2000.
- Demo 04, adegan 2: 9.000 toko adalah angka puncak 2004, bukan 2000. Ubah narasi dan label ke 2004, atau hapus angka itu dari kerangka 2000.
- Demo 04, timeline adegan 3 dan teks lain yang tidak terverifikasi: hapus `$300B`, `6,000×`, `$0 value`, `20M+`, `Watch Now via browser`, `Chapter 11 value`.
- Demo 04, motif tertawa: Hastings tidak menggambarkan Blockbuster tertawa, dan Antioco menyatakan tidak ikut rapat. Jangan dipakai.
