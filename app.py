from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


class APIError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def current_timestamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def integer_value(value, field: str, minimum: int = 0) -> int:
    if isinstance(value, bool):
        raise APIError(400, f"{field} harus berupa angka bulat.")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise APIError(400, f"{field} harus berupa angka bulat.")
    if isinstance(value, float) and not value.is_integer():
        raise APIError(400, f"{field} harus berupa angka bulat.")
    if number < minimum:
        raise APIError(400, f"{field} minimal {minimum}.")
    return number


def product_values(data: dict) -> tuple[str, int, int]:
    if not isinstance(data, dict):
        raise APIError(400, "Data produk tidak valid.")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise APIError(400, "Nama produk wajib diisi.")
    name = name.strip()
    if len(name) > 120:
        raise APIError(400, "Nama produk maksimal 120 karakter.")
    price = integer_value(data.get("price"), "Harga")
    stock = integer_value(data.get("stock"), "Stok")
    return name, price, stock


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        connection = self.connect()
        try:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    price INTEGER NOT NULL CHECK (price >= 0),
                    stock INTEGER NOT NULL CHECK (stock >= 0),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sales (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    total INTEGER NOT NULL CHECK (total >= 0),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sale_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
                    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                    product_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    unit_price INTEGER NOT NULL CHECK (unit_price >= 0)
                );

                CREATE INDEX IF NOT EXISTS idx_sales_created_at ON sales(created_at);
                """
            )
            connection.commit()
        finally:
            connection.close()

    def list_products(self, search: str = "") -> list[dict]:
        query = "SELECT id, name, price, stock, created_at FROM products"
        params: list = []
        if search:
            query += " WHERE name LIKE ?"
            params.append(f"%{search}%")
        query += " ORDER BY name COLLATE NOCASE, id"
        connection = self.connect()
        try:
            rows = connection.execute(query, params).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def create_product(self, name: str, price: int, stock: int) -> dict:
        connection = self.connect()
        try:
            cursor = connection.execute(
                "INSERT INTO products (name, price, stock, created_at) VALUES (?, ?, ?, ?)",
                (name, price, stock, current_timestamp()),
            )
            connection.commit()
            row = connection.execute(
                "SELECT id, name, price, stock, created_at FROM products WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            return dict(row)
        finally:
            connection.close()

    def update_product(self, product_id: int, name: str, price: int, stock: int) -> dict:
        connection = self.connect()
        try:
            cursor = connection.execute(
                "UPDATE products SET name = ?, price = ?, stock = ? WHERE id = ?",
                (name, price, stock, product_id),
            )
            if cursor.rowcount == 0:
                raise APIError(404, "Produk tidak ditemukan.")
            connection.commit()
            row = connection.execute(
                "SELECT id, name, price, stock, created_at FROM products WHERE id = ?",
                (product_id,),
            ).fetchone()
            return dict(row)
        finally:
            connection.close()

    def create_sale(self, items) -> dict:
        if not isinstance(items, list) or not items:
            raise APIError(400, "Keranjang belanja kosong.")
        quantities: dict[int, int] = {}
        for item in items:
            if not isinstance(item, dict):
                raise APIError(400, "Data item transaksi tidak valid.")
            product_id = integer_value(item.get("product_id"), "ID produk", 1)
            quantity = integer_value(item.get("quantity"), "Jumlah", 1)
            quantities[product_id] = quantities.get(product_id, 0) + quantity

        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            total = 0
            lines = []
            for product_id, quantity in quantities.items():
                product = connection.execute(
                    "SELECT id, name, price, stock FROM products WHERE id = ?",
                    (product_id,),
                ).fetchone()
                if product is None:
                    raise APIError(404, f"Produk ID {product_id} tidak ditemukan.")
                if product["stock"] < quantity:
                    raise APIError(400, f"Stok {product['name']} tidak mencukupi.")
                total += product["price"] * quantity
                lines.append((product, quantity))

            cursor = connection.execute(
                "INSERT INTO sales (total, created_at) VALUES (?, ?)",
                (total, current_timestamp()),
            )
            sale_id = cursor.lastrowid
            for product, quantity in lines:
                connection.execute(
                    """
                    INSERT INTO sale_items (sale_id, product_id, product_name, quantity, unit_price)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        sale_id,
                        product["id"],
                        product["name"],
                        quantity,
                        product["price"],
                    ),
                )
                connection.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?",
                    (quantity, product["id"]),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return self.get_sale(sale_id)

    def get_sale(self, sale_id: int) -> dict:
        connection = self.connect()
        try:
            sale = connection.execute(
                "SELECT id, total, created_at FROM sales WHERE id = ?",
                (sale_id,),
            ).fetchone()
            if sale is None:
                raise APIError(404, "Transaksi tidak ditemukan.")
            items = connection.execute(
                """
                SELECT product_id, product_name, quantity, unit_price
                FROM sale_items WHERE sale_id = ? ORDER BY id
                """,
                (sale_id,),
            ).fetchall()
            result = dict(sale)
            result["items"] = []
            for item in items:
                line = dict(item)
                line["subtotal"] = line["quantity"] * line["unit_price"]
                result["items"].append(line)
            return result
        finally:
            connection.close()

    def list_sales(self) -> list[dict]:
        connection = self.connect()
        try:
            rows = connection.execute(
                """
                SELECT s.id, s.total, s.created_at, COALESCE(SUM(si.quantity), 0) AS item_count
                FROM sales s
                LEFT JOIN sale_items si ON si.sale_id = s.id
                GROUP BY s.id
                ORDER BY s.id DESC
                LIMIT 100
                """
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def get_report(self, day: str | None = None) -> dict:
        day = day or current_timestamp()[:10]
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise APIError(400, "Tanggal harus menggunakan format YYYY-MM-DD.")
        connection = self.connect()
        try:
            summary = connection.execute(
                """
                SELECT COUNT(*) AS transaction_count, COALESCE(SUM(total), 0) AS total_sales
                FROM sales WHERE date(created_at) = ?
                """,
                (day,),
            ).fetchone()
            top_products = connection.execute(
                """
                SELECT si.product_name, SUM(si.quantity) AS quantity,
                       SUM(si.quantity * si.unit_price) AS total
                FROM sale_items si
                JOIN sales s ON s.id = si.sale_id
                WHERE date(s.created_at) = ?
                GROUP BY si.product_name
                ORDER BY total DESC, si.product_name
                LIMIT 5
                """,
                (day,),
            ).fetchall()
            return {
                "date": day,
                "transaction_count": summary["transaction_count"],
                "total_sales": summary["total_sales"],
                "top_products": [dict(row) for row in top_products],
            }
        finally:
            connection.close()


class KasirmHandler(BaseHTTPRequestHandler):
    server_version = "Kasirm/1.0"

    @property
    def db(self) -> Database:
        return self.server.db

    def do_GET(self) -> None:
        self.handle_request(self.get_route)

    def do_POST(self) -> None:
        self.handle_request(self.post_route)

    def do_PUT(self) -> None:
        self.handle_request(self.put_route)

    def handle_request(self, callback) -> None:
        try:
            callback()
        except APIError as error:
            self.send_json(error.status, {"error": error.message})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as error:
            self.log_error("Request failed: %s", error)
            self.send_json(500, {"error": "Terjadi kesalahan server."})

    def get_route(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            self.send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            self.serve_static(path[len("/static/"):])
            return
        if path == "/api/products":
            search = parse_qs(parsed.query).get("search", [""])[0]
            self.send_json(200, self.db.list_products(search))
            return
        if path == "/api/sales":
            self.send_json(200, self.db.list_sales())
            return
        if path == "/api/report":
            day = parse_qs(parsed.query).get("date", [None])[0]
            self.send_json(200, self.db.get_report(day))
            return
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "sales"]:
            sale_id = integer_value(parts[2], "ID transaksi", 1)
            self.send_json(200, self.db.get_sale(sale_id))
            return
        self.send_json(404, {"error": "Endpoint tidak ditemukan."})

    def post_route(self) -> None:
        path = urlparse(self.path).path
        data = self.read_json()
        if path == "/api/products":
            name, price, stock = product_values(data)
            product = self.db.create_product(name, price, stock)
            self.send_json(201, product)
            return
        if path == "/api/sales":
            sale = self.db.create_sale(data.get("items"))
            self.send_json(201, sale)
            return
        self.send_json(404, {"error": "Endpoint tidak ditemukan."})

    def put_route(self) -> None:
        path = urlparse(self.path).path
        parts = path.strip("/").split("/")
        if len(parts) != 3 or parts[:2] != ["api", "products"]:
            self.send_json(404, {"error": "Endpoint tidak ditemukan."})
            return
        product_id = integer_value(parts[2], "ID produk", 1)
        name, price, stock = product_values(self.read_json())
        product = self.db.update_product(product_id, name, price, stock)
        self.send_json(200, product)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise APIError(400, "Content-Length tidak valid.")
        if length <= 0 or length > 1_000_000:
            raise APIError(400, "Body request tidak valid.")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise APIError(400, "Body JSON tidak valid.")
        if not isinstance(data, dict):
            raise APIError(400, "Body JSON harus berupa objek.")
        return data

    def send_json(self, status: int, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, relative: str) -> None:
        file_path = (STATIC_DIR / relative).resolve()
        if STATIC_DIR.resolve() not in file_path.parents or not file_path.is_file():
            raise APIError(404, "File tidak ditemukan.")
        content_types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
        }
        content_type = content_types.get(file_path.suffix, "application/octet-stream")
        self.send_file(file_path, content_type)

    def send_file(self, file_path: Path, content_type: str) -> None:
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class KasirmServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], db: Database):
        self.db = db
        super().__init__(address, KasirmHandler)


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    db_path = os.environ.get("KASIRM_DB_PATH", str(BASE_DIR / "kasirm.db"))
    db = Database(db_path)
    server = KasirmServer(("127.0.0.1", port), db)
    print(f"Kasirm berjalan di http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
