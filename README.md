# Kasirm

Aplikasi kasir untuk toko UMKM dengan database SQLite.

## Fitur

- Halaman login dengan akun `admin` dan `kasir`.
- Password disimpan dalam bentuk hash dan sesi menggunakan cookie HttpOnly.
- Admin dapat mengelola produk, melihat seluruh transaksi, dan membuat rekap bulanan.
- Kasir dapat menggunakan kasir dan mencetak struk transaksi sendiri.
- Keranjang belanja dan checkout dengan pengurangan stok otomatis.
- Printer thermal/SPP melalui koneksi RFCOMM di Linux/BlueZ.

## Teknologi

- Python 3.10 atau lebih baru.
- SQLite untuk penyimpanan data.
- HTML, CSS, dan JavaScript untuk antarmuka.
- Tanpa dependency eksternal.

## Menjalankan aplikasi

Pada database baru, tentukan password awal melalui variabel lingkungan:

```bash
export KASIRM_ADMIN_PASSWORD='<password-admin>'
export KASIRM_KASIR_PASSWORD='<password-kasir>'
python3 app.py
```

Password minimal 8 karakter. Ganti nilai placeholder dengan password Anda sendiri. Username awal adalah `admin` dan `kasir`. Variabel tersebut hanya dibutuhkan saat pengguna awal belum dibuat.

Buka `http://127.0.0.1:8000` di browser. Database `kasirm.db` dibuat otomatis di folder proyek.

Variabel lingkungan opsional:

- `PORT`: port server, default `8000`.
- `KASIRM_DB_PATH`: lokasi file database SQLite.

## Printer thermal/SPP

1. Pasangkan printer dengan komputer melalui pengaturan Bluetooth sistem.
2. Catat alamat MAC Bluetooth dan channel RFCOMM printer.
3. Admin membuka tab **Printer**, mengisi alamat MAC dan channel, lalu mengaktifkan printer.
4. Gunakan **Cetak tes** untuk memeriksa koneksi.
5. Setelah pengaturan aktif, struk akan dikirim otomatis setelah checkout dan dapat dicetak ulang dari detail transaksi.

Koneksi SPP menggunakan socket RFCOMM dan memerlukan Linux dengan BlueZ. Web Bluetooth tidak digunakan karena tidak mendukung koneksi SPP/classic. Sistem operasi lain memerlukan bridge native yang sesuai.

## Pengujian

```bash
python3 -m unittest discover -s tests -v
```

Pengujian printer menggunakan mock socket sehingga tidak memerlukan hardware Bluetooth.
