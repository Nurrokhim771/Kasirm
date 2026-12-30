from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from printer import PrinterError, ReceiptPrinter, build_receipt, build_test_receipt

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
SESSION_COOKIE = "kasirm_session"
SESSION_DURATION_HOURS = 8
PASSWORD_ITERATIONS = 200_000
MAC_PATTERN = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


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


def hash_password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    ).hex()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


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
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'kasir')),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at TEXT NOT NULL
                );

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
                    created_at TEXT NOT NULL,
                    user_id INTEGER
                );

                CREATE TABLE IF NOT EXISTS sale_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
                    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                    product_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    unit_price INTEGER NOT NULL CHECK (unit_price >= 0)
                );

                CREATE TABLE IF NOT EXISTS printer_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    mac_address TEXT NOT NULL DEFAULT '',
                    channel INTEGER NOT NULL DEFAULT 1,
                    enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_sales_created_at ON sales(created_at);
                """
            )
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(sales)")
            }
            if "user_id" not in columns:
                connection.execute("ALTER TABLE sales ADD COLUMN user_id INTEGER")
            connection.execute(
                """
                INSERT OR IGNORE INTO printer_settings
                    (id, mac_address, channel, enabled, updated_at)
                VALUES (1, '', 1, 0, ?)
                """,
                (current_timestamp(),),
            )
            connection.commit()
        finally:
            connection.close()

    def get_user_by_username(self, username: str) -> dict | None:
        connection = self.connect()
        try:
            row = connection.execute(
                "SELECT id, username, role FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            connection.close()

    def create_user(self, username: str, password: str, role: str) -> dict:
        if not isinstance(username, str):
            raise APIError(400, "Username wajib diisi.")
        username = username.strip().lower()
        if not re.fullmatch(r"[a-z0-9_.-]{3,50}", username):
            raise APIError(
                400, "Username 3-50 karakter dan hanya boleh berisi huruf, angka, titik, strip, atau underscore."
            )
        if not isinstance(password, str) or len(password) < 8:
            raise APIError(400, "Password minimal 8 karakter.")
        if role not in {"admin", "kasir"}:
            raise APIError(400, "Role tidak valid.")
        salt = secrets.token_bytes(16)
        connection = self.connect()
        try:
            cursor = connection.execute(
                """
                INSERT INTO users (username, password_salt, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (username, salt.hex(), hash_password(password, salt), role, current_timestamp()),
            )
            connection.commit()
            return {"id": cursor.lastrowid, "username": username, "role": role}
        except sqlite3.IntegrityError:
            raise APIError(409, "Username sudah digunakan.")
        finally:
            connection.close()

    def authenticate(self, username: str, password: str) -> dict | None:
        if not isinstance(username, str) or not isinstance(password, str):
            return None
        connection = self.connect()
        try:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
                (username.strip(),),
            ).fetchone()
            if row is None:
                return None
            candidate = hash_password(password, bytes.fromhex(row["password_salt"]))
            if not hmac.compare_digest(candidate, row["password_hash"]):
                return None
            return {"id": row["id"], "username": row["username"], "role": row["role"]}
        finally:
            connection.close()

    def ensure_initial_users(self) -> None:
        users = (
            ("admin", "admin", "KASIRM_ADMIN_PASSWORD"),
            ("kasir", "kasir", "KASIRM_KASIR_PASSWORD"),
        )
        for username, role, variable in users:
            if self.get_user_by_username(username) is None:
                password = os.environ.get(variable)
                if not password:
                    raise RuntimeError(
                        f"Set {variable} untuk membuat pengguna awal {username}."
                    )
                self.create_user(username, password, role)

    def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        expires_at = datetime.now() + timedelta(hours=SESSION_DURATION_HOURS)
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (hash_token(token), user_id, expires_at.isoformat(timespec="seconds")),
            )
            connection.commit()
        finally:
            connection.close()
        return token

    def get_session_user(self, token: str | None) -> dict | None:
        if not token:
            return None
        connection = self.connect()
        try:
            row = connection.execute(
                """
                SELECT u.id, u.username, u.role, s.expires_at
                FROM sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (hash_token(token),),
            ).fetchone()
            if row is None:
                return None
            try:
                expired = datetime.fromisoformat(row["expires_at"]) <= datetime.now()
            except ValueError:
                expired = True
            if expired:
                connection.execute(
                    "DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),)
                )
                connection.commit()
                return None
            return {"id": row["id"], "username": row["username"], "role": row["role"]}
        finally:
            connection.close()

    def delete_session(self, token: str) -> None:
        connection = self.connect()
        try:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),)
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

    def create_sale(self, items, user_id: int | None = None) -> dict:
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
                "INSERT INTO sales (total, created_at, user_id) VALUES (?, ?, ?)",
                (total, current_timestamp(), user_id),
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
                "SELECT id, total, created_at, user_id FROM sales WHERE id = ?",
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
                SELECT s.id, s.total, s.created_at, s.user_id,
                       COALESCE(SUM(si.quantity), 0) AS item_count,
                       u.username AS cashier_name
                FROM sales s
                LEFT JOIN sale_items si ON si.sale_id = s.id
                LEFT JOIN users u ON u.id = s.user_id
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

    def get_monthly_report(self, month: str) -> dict:
        if not re.fullmatch(r"\d{4}-\d{2}", month or ""):
            raise APIError(400, "Bulan harus menggunakan format YYYY-MM.")
        try:
            year, month_number = (int(part) for part in month.split("-"))
            start = date(year, month_number, 1)
        except ValueError:
            raise APIError(400, "Bulan tidak valid.")
        if month_number == 12:
            end = date(year + 1, 1, 1)
        else:
            end = date(year, month_number + 1, 1)
        connection = self.connect()
        try:
            summary = connection.execute(
                """
                SELECT COUNT(*) AS transaction_count, COALESCE(SUM(total), 0) AS total_sales
                FROM sales WHERE created_at >= ? AND created_at < ?
                """,
                (start.isoformat(), end.isoformat()),
            ).fetchone()
            daily_sales = connection.execute(
                """
                SELECT date(created_at) AS day, COUNT(*) AS transaction_count,
                       SUM(total) AS total_sales
                FROM sales WHERE created_at >= ? AND created_at < ?
                GROUP BY date(created_at) ORDER BY day
                """,
                (start.isoformat(), end.isoformat()),
            ).fetchall()
            top_products = connection.execute(
                """
                SELECT si.product_name, SUM(si.quantity) AS quantity,
                       SUM(si.quantity * si.unit_price) AS total
                FROM sale_items si
                JOIN sales s ON s.id = si.sale_id
                WHERE s.created_at >= ? AND s.created_at < ?
                GROUP BY si.product_name
                ORDER BY total DESC, si.product_name
                LIMIT 5
                """,
                (start.isoformat(), end.isoformat()),
            ).fetchall()
            return {
                "month": month,
                "transaction_count": summary["transaction_count"],
                "total_sales": summary["total_sales"],
                "daily_sales": [dict(row) for row in daily_sales],
                "top_products": [dict(row) for row in top_products],
            }
        finally:
            connection.close()

    def get_printer_settings(self) -> dict:
        connection = self.connect()
        try:
            row = connection.execute(
                "SELECT id, mac_address, channel, enabled FROM printer_settings WHERE id = 1"
            ).fetchone()
            result = dict(row)
            result["enabled"] = bool(result["enabled"])
            return result
        finally:
            connection.close()

    def update_printer_settings(
        self, mac_address: str, channel: int, enabled: bool
    ) -> dict:
        if not isinstance(enabled, bool):
            raise APIError(400, "Status printer harus berupa true atau false.")
        mac_address = str(mac_address or "").strip().upper()
        channel = integer_value(channel, "Channel RFCOMM", 1)
        if channel > 30:
            raise APIError(400, "Channel RFCOMM maksimal 30.")
        if mac_address and not MAC_PATTERN.fullmatch(mac_address):
            raise APIError(400, "Alamat MAC Bluetooth tidak valid.")
        if enabled and not mac_address:
            raise APIError(400, "Alamat MAC Bluetooth wajib diisi saat printer aktif.")
        connection = self.connect()
        try:
            connection.execute(
                """
                UPDATE printer_settings
                SET mac_address = ?, channel = ?, enabled = ?, updated_at = ?
                WHERE id = 1
                """,
                (mac_address, channel, int(enabled), current_timestamp()),
            )
            connection.commit()
        finally:
            connection.close()
        return self.get_printer_settings()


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

    def session_token(self) -> str | None:
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except Exception:
            return None
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else None

    def current_user(self) -> dict | None:
        return self.db.get_session_user(self.session_token())

    def require_user(self, roles: set[str] | None = None) -> dict:
        user = self.current_user()
        if user is None:
            raise APIError(401, "Silakan login terlebih dahulu.")
        if roles is not None and user["role"] not in roles:
            raise APIError(403, "Anda tidak memiliki akses ke fitur ini.")
        return user

    def get_route(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            self.send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            self.serve_static(path[len("/static/"):])
            return
        if path == "/api/auth/me":
            self.send_json(200, {"user": self.current_user()})
            return

        user = self.require_user()
        if path == "/api/products":
            search = parse_qs(parsed.query).get("search", [""])[0]
            self.send_json(200, self.db.list_products(search))
            return
        if path == "/api/sales":
            self.require_user({"admin"})
            self.send_json(200, self.db.list_sales())
            return
        if path == "/api/report":
            self.require_user({"admin"})
            query = parse_qs(parsed.query)
            if query.get("month"):
                self.send_json(200, self.db.get_monthly_report(query["month"][0]))
            else:
                self.send_json(200, self.db.get_report(query.get("date", [None])[0]))
            return
        if path == "/api/printer/settings":
            self.send_json(200, self.db.get_printer_settings())
            return
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "sales"]:
            sale_id = integer_value(parts[2], "ID transaksi", 1)
            sale = self.db.get_sale(sale_id)
            if user["role"] != "admin" and sale["user_id"] != user["id"]:
                raise APIError(403, "Anda tidak dapat melihat transaksi pengguna lain.")
            self.send_json(200, sale)
            return
        self.send_json(404, {"error": "Endpoint tidak ditemukan."})

    def post_route(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/auth/login":
            data = self.read_json()
            user = self.db.authenticate(data.get("username"), data.get("password"))
            if user is None:
                raise APIError(401, "Username atau password salah.")
            token = self.db.create_session(user["id"])
            cookie = (
                f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; "
                f"Max-Age={SESSION_DURATION_HOURS * 3600}"
            )
            self.send_json(200, {"user": user}, {"Set-Cookie": cookie})
            return
        if path == "/api/auth/logout":
            token = self.session_token()
            if token:
                self.db.delete_session(token)
            cookie = f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            self.send_json(200, {"ok": True}, {"Set-Cookie": cookie})
            return

        user = self.require_user()
        if path == "/api/products":
            self.require_user({"admin"})
            name, price, stock = product_values(self.read_json())
            product = self.db.create_product(name, price, stock)
            self.send_json(201, product)
            return
        if path == "/api/sales":
            data = self.read_json()
            sale = self.db.create_sale(data.get("items"), user["id"])
            self.send_json(201, sale)
            return
        if path == "/api/printer/test":
            self.send_printer(build_test_receipt())
            self.send_json(200, {"ok": True})
            return
        if path == "/api/printer/print":
            data = self.read_json()
            sale_id = integer_value(data.get("sale_id"), "ID transaksi", 1)
            sale = self.db.get_sale(sale_id)
            if user["role"] != "admin" and sale["user_id"] != user["id"]:
                raise APIError(403, "Anda tidak dapat mencetak transaksi pengguna lain.")
            self.send_printer(build_receipt(sale))
            self.send_json(200, {"ok": True})
            return
        self.send_json(404, {"error": "Endpoint tidak ditemukan."})

    def put_route(self) -> None:
        self.require_user()
        path = urlparse(self.path).path
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "products"]:
            self.require_user({"admin"})
            product_id = integer_value(parts[2], "ID produk", 1)
            name, price, stock = product_values(self.read_json())
            product = self.db.update_product(product_id, name, price, stock)
            self.send_json(200, product)
            return
        if path == "/api/printer/settings":
            self.require_user({"admin"})
            data = self.read_json()
            settings = self.db.update_printer_settings(
                data.get("mac_address"), data.get("channel"), data.get("enabled")
            )
            self.send_json(200, settings)
            return
        self.send_json(404, {"error": "Endpoint tidak ditemukan."})

    def send_printer(self, payload: bytes) -> None:
        try:
            ReceiptPrinter(self.db.get_printer_settings()).send(payload)
        except PrinterError as error:
            raise APIError(400, str(error))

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

    def send_json(self, status: int, payload, headers: dict | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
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
    db.ensure_initial_users()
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
