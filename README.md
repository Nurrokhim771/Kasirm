# Kasirm

Aplikasi kasir untuk toko UMKM dengan database SQLite.

## Fitur

- Kasir dengan keranjang belanja dan checkout.
- Manajemen produk, harga, dan stok.
- Pengurangan stok otomatis setelah transaksi.
- Riwayat transaksi dan detail struk.
- Laporan penjualan harian dan produk terlaris.

## Teknologi

- Python 3.10 atau lebih baru.
- SQLite untuk penyimpanan data.
- HTML, CSS, dan JavaScript untuk antarmuka.
- Tanpa dependency eksternal.

## Menjalankan aplikasi

```bash
python3 app.py
```

Buka `http://127.0.0.1:8000` di browser. Database `kasirm.db` dibuat otomatis di folder proyek.

Variabel lingkungan opsional:

- `PORT`: port server, default `8000`.
- `KASIRM_DB_PATH`: lokasi file database SQLite.

## Pengujian

```bash
python3 -m unittest discover -s tests -v
```
