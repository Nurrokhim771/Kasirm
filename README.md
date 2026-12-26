# Kasirm

Aplikasi kasir (Point of Sale) untuk toko UMKM dengan database SQLite dan tampilan simpel modern.

## Fitur

- **Kasir (POS)**: Pilih produk, keranjang belanja, checkout
- **Manajemen Produk**: Tambah, edit, hapus produk dengan stok
- **Riwayat Transaksi**: Lihat semua transaksi yang pernah dilakukan
- **Dashboard**: Statistik penjualan real-time
- **Database SQLite**: Tidak perlu setup database server

## Tech Stack

- **Backend**: Python Flask
- **Database**: SQLite
- **Frontend**: HTML, CSS, Vanilla JavaScript

## Cara Menjalankan

```bash
# Install dependencies
pip install -r requirements.txt

# Jalankan aplikasi
python app.py
```

Buka browser di `http://localhost:5000`

## Struktur Database

- **products**: Data produk (nama, harga, stok)
- **transactions**: Data transaksi (total, timestamp)
- **transaction_items**: Detail item per transaksi

## Lisensi

MIT
