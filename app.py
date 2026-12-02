import argparse
import json
import re
import sqlite3
import webbrowser
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
MIN_WEIGHT_KG = 0.1
MAX_WEIGHT_KG = 30

STATUS = {
    "new": "Yangi",
    "assigned": "Biriktirilgan",
    "in_transit": "Yo‘lda",
    "delivered": "Yetkazildi",
    "failed": "Yetkazilmadi",
    "cancelled": "Bekor qilindi",
}
TRANSITIONS = {
    "assigned": ("in_transit", "cancelled"),
    "in_transit": ("delivered", "failed"),
    "delivered": (),
    "failed": (),
    "cancelled": (),
}


class RuleError(ValueError):
    pass


def valid_weight(value):
    """Jo‘natma og‘irligi kilogrammda, 0.1 va 30 chegaralari bilan."""
    return type(value) in (int, float) and MIN_WEIGHT_KG <= value <= MAX_WEIGHT_KG


def required_text(value, label, limit=120):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise RuleError(f"{label} maydoniga 1–{limit} ta belgi kiriting.")
    return value.strip()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CourierStore:
    def __init__(self, path, *, seed=True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY, customer TEXT NOT NULL, parcel TEXT NOT NULL,
                    weight REAL NOT NULL, pickup TEXT NOT NULL, dropoff TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS couriers (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, area TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS shipments (
                    id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
                    courier_id INTEGER NOT NULL REFERENCES couriers(id), status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, shipment_id INTEGER NOT NULL REFERENCES shipments(id),
                    status TEXT NOT NULL, note TEXT NOT NULL, happened_at TEXT NOT NULL
                );
            """)
        if seed:
            self.seed_demo()

    @contextmanager
    def connect(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db

    def seed_demo(self):
        with self.connect(write=True) as db:
            if db.execute("SELECT EXISTS (SELECT 1 FROM couriers UNION ALL SELECT 1 FROM orders)").fetchone()[0]:
                return
            db.executemany(
                "INSERT INTO couriers(name, area, active) VALUES (?, ?, ?)",
                [("Aziza Karimova", "Markaz", 1), ("Jasur Akramov", "Shimoliy hudud", 1),
                 ("Madina Yo‘ldosheva", "Janubiy hudud", 1), ("Sardor Salimov", "G‘arbiy hudud", 0)],
            )
            db.executemany(
                "INSERT INTO orders(customer, parcel, weight, pickup, dropoff) VALUES (?, ?, ?, ?, ?)",
                [
                    ("Nilufar Rahimova", "Hujjatlar", .3, "Namunaviy ombor, 1", "Yangiobod ko‘chasi, 24"),
                    ("Anvar Saidov", "Kichik quti", 2.1, "Namunaviy ombor, 1", "Bog‘bonlar ko‘chasi, 15"),
                    ("Diyora Islomova", "Kitoblar", 1.5, "Namunaviy ombor, 1", "Mustaqillik yo‘li, 8"),
                    ("Umid Otabekov", "Uy anjomlari", 4.2, "Namunaviy ombor, 2", "Navbahor ko‘chasi, 49"),
                    ("Lola Sobirova", "Sovg‘a qutisi", .8, "Namunaviy ombor, 2", "Quyoshli ko‘cha, 32"),
                ],
            )
            stamp = now()
            for order, courier, status in [(1, 1, "delivered"), (2, 2, "in_transit"), (3, 3, "assigned")]:
                shipment = db.execute(
                    "INSERT INTO shipments(order_id, courier_id, status) VALUES (?, ?, ?)",
                    (order, courier, status),
                ).lastrowid
                steps = ["assigned", "in_transit", "delivered"]
                for step in steps[:steps.index(status) + 1]:
                    self.add_event(db, shipment, step, "Namuna yozuvi", stamp)

    @staticmethod
    def add_event(db, shipment, status, note="", stamp=None):
        db.execute(
            "INSERT INTO events(shipment_id, status, note, happened_at) VALUES (?, ?, ?, ?)",
            (shipment, status, note, stamp or now()),
        )

    def snapshot(self):
        queries = {
            "orders": "SELECT o.*, s.id AS shipment_id, COALESCE(s.status, 'new') AS status "
                      "FROM orders o LEFT JOIN shipments s ON o.id = s.order_id ORDER BY o.id DESC",
            "couriers": "SELECT * FROM couriers ORDER BY id",
            "shipments": "SELECT * FROM shipments ORDER BY id DESC",
            "events": "SELECT * FROM events ORDER BY id",
        }
        with self.connect() as db:
            state = {key: [dict(row) for row in db.execute(query)] for key, query in queries.items()}
        return {**state, "labels": STATUS, "transitions": TRANSITIONS}

    def create_order(self, data):
        if not valid_weight(data.get("weight")):
            raise RuleError("Og‘irlik 0,1–30 kg oralig‘ida bo‘lishi kerak.")
        values = (
            required_text(data.get("customer"), "Qabul qiluvchi", 80),
            required_text(data.get("parcel"), "Jo‘natma nomi", 80),
            data["weight"],
            required_text(data.get("pickup"), "Olib ketish manzili"),
            required_text(data.get("dropoff"), "Yetkazish manzili"),
        )
        with self.connect(write=True) as db:
            return db.execute(
                "INSERT INTO orders(customer, parcel, weight, pickup, dropoff) VALUES (?, ?, ?, ?, ?)",
                values,
            ).lastrowid

    def change_address(self, order, data):
        pickup = required_text(data.get("pickup"), "Olib ketish manzili")
        dropoff = required_text(data.get("dropoff"), "Yetkazish manzili")
        with self.connect(write=True) as db:
            shipment = db.execute("SELECT status FROM shipments WHERE order_id = ?", (order,)).fetchone()
            if shipment and shipment["status"] != "assigned":
                raise RuleError("Manzilni jo‘natma yo‘lga chiqishidan oldin tahrirlash mumkin.")
            result = db.execute("UPDATE orders SET pickup = ?, dropoff = ? WHERE id = ?", (pickup, dropoff, order))
            if not result.rowcount:
                raise RuleError("Buyurtma topilmadi.")
        return order

    def create_courier(self, data):
        name = required_text(data.get("name"), "Kuryer ismi", 80)
        area = required_text(data.get("area"), "Xizmat hududi", 80)
        with self.connect(write=True) as db:
            return db.execute("INSERT INTO couriers(name, area) VALUES (?, ?)", (name, area)).lastrowid

    def set_courier_activity(self, courier, data):
        active = data.get("active")
        if type(active) is not bool:
            raise RuleError("Kuryerning faollik holatini tanlang.")
        with self.connect(write=True) as db:
            if not active and db.execute(
                "SELECT 1 FROM shipments WHERE courier_id = ? AND status IN ('assigned', 'in_transit')",
                (courier,),
            ).fetchone():
                raise RuleError("Kuryerning bajarilayotgan jo‘natmalari bor.")
            result = db.execute("UPDATE couriers SET active = ? WHERE id = ?", (active, courier))
            if not result.rowcount:
                raise RuleError("Kuryer topilmadi.")
        return courier

    def create_shipment(self, data):
        order = data.get("order_id")
        courier = data.get("courier_id")
        if any(type(value) is not int or not 0 < value < 2**63 for value in (order, courier)):
            raise RuleError("Buyurtma va kuryerni tanlang.")
        with self.connect(write=True) as db:
            if not db.execute("SELECT 1 FROM orders WHERE id = ?", (order,)).fetchone():
                raise RuleError("Buyurtma topilmadi.")
            if db.execute("SELECT 1 FROM shipments WHERE order_id = ?", (order,)).fetchone():
                raise RuleError("Bu buyurtma uchun jo‘natma mavjud.")
            if not db.execute("SELECT 1 FROM couriers WHERE id = ? AND active = 1", (courier,)).fetchone():
                raise RuleError("Faol kuryerni tanlang.")
            shipment = db.execute(
                "INSERT INTO shipments(order_id, courier_id, status) VALUES (?, ?, 'assigned')",
                (order, courier),
            ).lastrowid
            self.add_event(db, shipment, "assigned")
        return shipment

    def update_shipment(self, shipment, data):
        target = data.get("status")
        with self.connect(write=True) as db:
            current = db.execute("SELECT status FROM shipments WHERE id = ?", (shipment,)).fetchone()
            if not current:
                raise RuleError("Jo‘natma topilmadi.")
            if target not in TRANSITIONS[current["status"]]:
                raise RuleError("Tanlangan holatga o‘tish tartibga mos kelmaydi.")
            note = required_text(data.get("note"), "Sabab", 200) if target in ("failed", "cancelled") else ""
            db.execute("UPDATE shipments SET status = ? WHERE id = ?", (target, shipment))
            self.add_event(db, shipment, target, note)
        return shipment


class CourierHandler(BaseHTTPRequestHandler):
    static_files = {
        "/": ("demo.html", "text/html; charset=utf-8"),
        "/demo.html": ("demo.html", "text/html; charset=utf-8"),
        "/demo.css": ("demo.css", "text/css; charset=utf-8"),
        "/demo.js": ("demo.js", "text/javascript; charset=utf-8"),
    }
    writes = {"/api/orders": "create_order", "/api/couriers": "create_courier", "/api/shipments": "create_shipment"}
    updates = {"orders": "change_address", "couriers": "set_courier_activity", "shipments": "update_shipment"}

    def send_content(self, status, payload, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, status, payload):
        self.send_content(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/state":
            self.send_json(200, self.server.store.snapshot())
        elif path in self.static_files:
            filename, mime = self.static_files[path]
            self.send_content(200, (ROOT / filename).read_bytes(), mime)
        else:
            self.send_json(404, {"error": "Sahifa topilmadi."})

    def body(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16_384 or self.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError
            return data
        except (ValueError, UnicodeError) as exc:
            raise RuleError("So‘rov ma’lumotlari noto‘g‘ri.") from exc

    def apply_change(self, action, *args, status=200):
        try:
            result = getattr(self.server.store, action)(*args, self.body())
        except RuleError as exc:
            self.send_json(400, {"error": str(exc)})
        else:
            self.send_json(status, {"id": result})

    def do_POST(self):
        action = self.writes.get(urlsplit(self.path).path)
        if not action:
            self.send_json(404, {"error": "Amal topilmadi."})
            return
        self.apply_change(action, status=201)

    def do_PATCH(self):
        match = re.fullmatch(r"/api/(orders|couriers|shipments)/([1-9][0-9]{0,17})", urlsplit(self.path).path)
        if not match:
            self.send_json(404, {"error": "Amal topilmadi."})
            return
        collection, item_id = match.groups()
        self.apply_change(self.updates[collection], int(item_id))


def main():
    parser = argparse.ArgumentParser(description="Kuryerlik xizmatining mahalliy laboratoriya demosi")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "kuryerlik.sqlite3")
    parser.add_argument("--open", action="store_true", help="Mahalliy sahifani brauzerda ochish")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), CourierHandler) as server:
        server.store = CourierStore(args.data)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Kuryerlik xizmati: {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
