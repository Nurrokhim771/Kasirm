import socket
import unittest
from unittest.mock import MagicMock, patch

from printer import PrinterError, ReceiptPrinter, build_receipt, build_test_receipt


class PrinterTest(unittest.TestCase):
    def test_receipt_contains_sale_details(self):
        sale = {
            "id": 7,
            "created_at": "2026-01-01T10:00:00",
            "total": 30000,
            "items": [
                {
                    "product_name": "Kopi susu",
                    "quantity": 2,
                    "unit_price": 15000,
                    "subtotal": 30000,
                }
            ],
        }
        receipt = build_receipt(sale)
        self.assertIn(b"Transaksi #7", receipt)
        self.assertIn("Kopi susu".encode("cp437"), receipt)
        self.assertIn(b"TOTAL: Rp30000", receipt)
        self.assertIn(b"TES PRINTER", build_test_receipt())

    def test_disabled_printer_raises_error(self):
        printer = ReceiptPrinter({"enabled": False, "mac_address": "", "channel": 1})
        with self.assertRaises(PrinterError):
            printer.send(b"test")

    @unittest.skipUnless(hasattr(socket, "AF_BLUETOOTH"), "Bluetooth socket tidak tersedia")
    def test_send_uses_rfcomm_connection(self):
        settings = {
            "enabled": True,
            "mac_address": "aa:bb:cc:dd:ee:ff",
            "channel": 1,
        }
        with patch("printer.socket.socket") as socket_factory:
            connection = MagicMock()
            socket_factory.return_value.__enter__.return_value = connection
            ReceiptPrinter(settings).send(b"receipt")
            socket_factory.assert_called_once_with(
                socket.AF_BLUETOOTH,
                socket.SOCK_STREAM,
                socket.BTPROTO_RFCOMM,
            )
            connection.connect.assert_called_once_with(("AA:BB:CC:DD:EE:FF", 1))
            connection.sendall.assert_called_once_with(b"receipt")


if __name__ == "__main__":
    unittest.main()
