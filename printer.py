import socket


class PrinterError(Exception):
    pass


def escpos_text(value) -> bytes:
    return str(value).encode("cp437", errors="replace")


def build_receipt(sale: dict) -> bytes:
    data = bytearray(b"\x1b@")
    data += b"\x1b\x61\x01"
    data += escpos_text("KASIRM\n")
    data += b"\x1b\x61\x00"
    data += escpos_text(f"Transaksi #{sale['id']}\n")
    data += escpos_text(f"{sale['created_at']}\n")
    data += escpos_text("-" * 32 + "\n")
    for item in sale["items"]:
        data += escpos_text(f"{item['product_name']}\n")
        data += escpos_text(
            f"  {item['quantity']} x Rp{item['unit_price']} = Rp{item['subtotal']}\n"
        )
    data += escpos_text("-" * 32 + "\n")
    data += escpos_text(f"TOTAL: Rp{sale['total']}\n\n\n")
    data += b"\x1dV\x00"
    return bytes(data)


def build_test_receipt() -> bytes:
    data = bytearray(b"\x1b@")
    data += b"\x1b\x61\x01"
    data += escpos_text("KASIRM\n")
    data += escpos_text("TES PRINTER BLUETOOTH\n")
    data += b"\x1b\x61\x00"
    data += escpos_text("Printer terhubung dengan benar.\n\n\n")
    data += b"\x1dV\x00"
    return bytes(data)


class ReceiptPrinter:
    def __init__(self, settings: dict):
        self.settings = settings

    def send(self, payload: bytes) -> None:
        if not self.settings.get("enabled") or not self.settings.get("mac_address"):
            raise PrinterError("Pengaturan printer belum diaktifkan.")
        if not hasattr(socket, "AF_BLUETOOTH") or not hasattr(socket, "BTPROTO_RFCOMM"):
            raise PrinterError("Printer SPP memerlukan Linux dengan dukungan BlueZ.")
        try:
            with socket.socket(
                socket.AF_BLUETOOTH,
                socket.SOCK_STREAM,
                socket.BTPROTO_RFCOMM,
            ) as connection:
                connection.settimeout(10)
                connection.connect(
                    (self.settings["mac_address"].upper(), self.settings["channel"])
                )
                connection.sendall(payload)
        except OSError as error:
            raise PrinterError(f"Tidak dapat terhubung ke printer: {error}")
