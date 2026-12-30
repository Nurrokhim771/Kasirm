import http.client
import json
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path

from app import Database, KasirmServer


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp_dir.name) / "api.db")
        self.admin = self.db.create_user("admin", "admin-password", "admin")
        self.kasir = self.db.create_user("kasir", "kasir-password", "kasir")
        self.server = KasirmServer(("127.0.0.1", 0), self.db)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp_dir.cleanup()

    def request(self, method, path, payload=None, cookie=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        body = json.dumps(payload) if payload is not None else None
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        data = json.loads(raw) if raw else {}
        result = (response.status, data, response.headers)
        connection.close()
        return result

    def login(self, username, password):
        status, data, headers = self.request(
            "POST",
            "/api/auth/login",
            {"username": username, "password": password},
        )
        self.assertEqual(status, 200, data)
        return headers.get("Set-Cookie").split(";", 1)[0]

    def test_login_logout_and_role_access(self):
        status, _, _ = self.request("GET", "/api/products")
        self.assertEqual(status, 401)

        admin_cookie = self.login("admin", "admin-password")
        kasir_cookie = self.login("kasir", "kasir-password")

        status, product, _ = self.request(
            "POST",
            "/api/products",
            {"name": "Kopi susu", "price": 15000, "stock": 10},
            admin_cookie,
        )
        self.assertEqual(status, 201, product)

        status, _, _ = self.request(
            "POST",
            "/api/products",
            {"name": "Roti", "price": 8000, "stock": 5},
            kasir_cookie,
        )
        self.assertEqual(status, 403)

        status, _, _ = self.request("GET", "/api/sales", cookie=kasir_cookie)
        self.assertEqual(status, 403)

        status, data, _ = self.request("GET", "/api/auth/me", cookie=kasir_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(data["user"]["role"], "kasir")

        status, _, _ = self.request("POST", "/api/auth/logout", cookie=kasir_cookie)
        self.assertEqual(status, 200)
        status, _, _ = self.request("GET", "/api/products", cookie=kasir_cookie)
        self.assertEqual(status, 401)

    def test_cashier_sale_and_admin_monthly_report(self):
        admin_cookie = self.login("admin", "admin-password")
        kasir_cookie = self.login("kasir", "kasir-password")
        status, product, _ = self.request(
            "POST",
            "/api/products",
            {"name": "Kopi susu", "price": 15000, "stock": 10},
            admin_cookie,
        )
        self.assertEqual(status, 201, product)

        status, sale, _ = self.request(
            "POST",
            "/api/sales",
            {"items": [{"product_id": product["id"], "quantity": 2}]},
            kasir_cookie,
        )
        self.assertEqual(status, 201, sale)
        self.assertEqual(sale["user_id"], self.kasir["id"])
        self.assertEqual(sale["total"], 30000)

        status, detail, _ = self.request(
            "GET", f"/api/sales/{sale['id']}", cookie=kasir_cookie
        )
        self.assertEqual(status, 200, detail)

        month = datetime.now().strftime("%Y-%m")
        status, report, _ = self.request(
            "GET", f"/api/report?month={month}", cookie=admin_cookie
        )
        self.assertEqual(status, 200, report)
        self.assertEqual(report["total_sales"], 30000)
        self.assertEqual(report["transaction_count"], 1)

        status, _, _ = self.request(
            "GET", f"/api/report?month={month}", cookie=kasir_cookie
        )
        self.assertEqual(status, 403)

        status, sales, _ = self.request("GET", "/api/sales", cookie=admin_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(sales[0]["cashier_name"], "kasir")

    def test_printer_settings_validation_and_permissions(self):
        admin_cookie = self.login("admin", "admin-password")
        kasir_cookie = self.login("kasir", "kasir-password")

        status, _, _ = self.request(
            "PUT",
            "/api/printer/settings",
            {"mac_address": "tidak-valid", "channel": 1, "enabled": True},
            admin_cookie,
        )
        self.assertEqual(status, 400)

        status, settings, _ = self.request(
            "PUT",
            "/api/printer/settings",
            {"mac_address": "aa:bb:cc:dd:ee:ff", "channel": 1, "enabled": True},
            admin_cookie,
        )
        self.assertEqual(status, 200, settings)
        self.assertTrue(settings["enabled"])
        self.assertEqual(settings["mac_address"], "AA:BB:CC:DD:EE:FF")

        status, _, _ = self.request(
            "PUT",
            "/api/printer/settings",
            {"mac_address": "", "channel": 1, "enabled": False},
            kasir_cookie,
        )
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
