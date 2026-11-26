import base64
import csv
import hashlib
import hmac
import io
import json
import mimetypes
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
PRODUCTS_IMG_DIR = os.path.join(STATIC_DIR, "images", "products")
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(BASE_DIR, "data"))
UPLOADED_IMG_DIR = os.path.join(DATA_DIR, "uploaded_images")
PRODUCTS_FILE = os.path.join(DATA_DIR, "products.json")
ORDERS_FILE = os.path.join(DATA_DIR, "orders.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
CATEGORIES_FILE = os.path.join(DATA_DIR, "categories.json")
ADMINS_FILE = os.path.join(DATA_DIR, "admins.json")

DEFAULT_SETTINGS = {
    "upi_id": "9810069119@upi",
    "upi_payee_name": "Xtuti by Poonam Barman",
    "facebook_url": "https://www.facebook.com/xtutipoonam/",
    "instagram_url": "https://www.instagram.com/xtutihome",
    "cod_enabled": False,
}

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "Xtutistoreadmin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "Xtuti@storebypoonam")
ADMIN_SECRET = os.environ.get("ADMIN_SECRET", f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}:xtuti")


def hash_password(pw):
    return hashlib.sha256(str(pw).encode("utf-8")).hexdigest()


def load_admins():
    admins = []
    if os.path.exists(ADMINS_FILE):
        try:
            with open(ADMINS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, list):
                    admins = [a for a in saved if a.get("username") and a.get("password_hash")]
        except (json.JSONDecodeError, OSError):
            pass
    if not admins:
        admins = [{"username": ADMIN_USERNAME, "password_hash": hash_password(ADMIN_PASSWORD)}]
    return admins


def save_admins(admins):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(ADMINS_FILE, "w", encoding="utf-8") as f:
        json.dump(admins, f, indent=2, ensure_ascii=False)


def make_token(username):
    sig = hmac.new(ADMIN_SECRET.encode("utf-8"), username.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{username}:{sig}"


def verify_token(token):
    if not token or ":" not in token:
        return None
    username, sig = token.split(":", 1)
    expected = make_token(username)
    if not hmac.compare_digest(token, expected):
        return None
    if any(a["username"] == username for a in load_admins()):
        return username
    return None


def load_settings():
    settings = dict(DEFAULT_SETTINGS)
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    settings.update({k: v for k, v in saved.items() if v is not None and v != ""})
        except (json.JSONDecodeError, OSError):
            pass
    return settings


def save_settings(settings):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)


def load_categories():
    cats = []
    if os.path.exists(CATEGORIES_FILE):
        try:
            with open(CATEGORIES_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, list):
                    cats = [str(c).strip() for c in saved if str(c).strip()]
        except (json.JSONDecodeError, OSError):
            pass
    if not cats:
        seen = set()
        for p in load_products():
            c = str(p.get("category", "")).strip()
            if c and c not in seen:
                seen.add(c)
                cats.append(c)
    return cats


def save_categories(categories):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CATEGORIES_FILE, "w", encoding="utf-8") as f:
        json.dump(categories, f, indent=2, ensure_ascii=False)


SEED_PRODUCTS_FILE = os.path.join(BASE_DIR, "seed", "products.json")


def load_products():
    if not os.path.exists(PRODUCTS_FILE) and os.path.exists(SEED_PRODUCTS_FILE):
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(SEED_PRODUCTS_FILE, "r", encoding="utf-8") as src, open(PRODUCTS_FILE, "w", encoding="utf-8") as dst:
            dst.write(src.read())
    with open(PRODUCTS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_products(products):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)


def load_orders():
    if not os.path.exists(ORDERS_FILE):
        return []
    try:
        with open(ORDERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def save_order(order_data):
    orders = load_orders()
    orders.append(order_data)
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(ORDERS_FILE, "w", encoding="utf-8") as f:
        json.dump(orders, f, indent=2, ensure_ascii=False)


def slugify(text):
    text = text.lower().replace("&", " ")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def save_base64_image(data_url, filename_hint):
    os.makedirs(UPLOADED_IMG_DIR, exist_ok=True)
    if "," in data_url:
        header, b64_data = data_url.split(",", 1)
    else:
        header, b64_data = "", data_url

    ext = ".jpg"
    if "image/png" in header:
        ext = ".png"
    elif "image/webp" in header:
        ext = ".webp"
    elif filename_hint and "." in filename_hint:
        cand = os.path.splitext(filename_hint)[1].lower()
        if cand in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            ext = cand

    safe_base = slugify(os.path.splitext(filename_hint or "product")[0]) or "product"
    filename = f"{safe_base}-{uuid.uuid4().hex[:6]}{ext}"
    out_path = os.path.join(UPLOADED_IMG_DIR, filename)
    with open(out_path, "wb") as f:
        f.write(base64.b64decode(b64_data))
    return f"/media/{filename}"


class StoreHandler(BaseHTTPRequestHandler):
    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _is_admin(self):
        token = self.headers.get("X-Admin-Token", "")
        return verify_token(token) is not None

    def _require_admin(self):
        if not self._is_admin():
            self._send_json(401, {"error": "Unauthorized. Please login again."})
            return False
        return True

    def _serve_file(self, file_path):
        if not os.path.isfile(file_path):
            self.send_error(404, "File not found")
            return
        mime_type, _ = mimetypes.guess_type(file_path)
        if not mime_type:
            mime_type = "application/octet-stream"
        if mime_type.startswith("text/") or mime_type == "application/javascript":
            mime_type += "; charset=utf-8"

        with open(file_path, "rb") as f:
            content = f.read()

        self.send_response(200)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(len(content)))
        if "/images/" in file_path.replace("\\", "/"):
            self.send_header("Cache-Control", "public, max-age=86400")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/health":
            return self._send_json(200, {"status": "ok"})

        if path == "/api/products":
            return self._send_json(200, load_products())

        if path == "/api/settings":
            return self._send_json(200, load_settings())

        if path == "/api/categories":
            return self._send_json(200, load_categories())

        if path == "/api/admin/orders":
            if not self._require_admin():
                return
            return self._send_json(200, list(reversed(load_orders())))

        if path == "/api/admin/users":
            if not self._require_admin():
                return
            return self._send_json(200, [{"username": a["username"]} for a in load_admins()])

        if path == "/api/admin/orders/export":
            if not self._require_admin():
                return
            buf = io.StringIO()
            buf.write("\ufeff")
            writer = csv.writer(buf)
            writer.writerow([
                "Order ID",
                "Date & Time",
                "Status",
                "Payment Method",
                "Shipping",
                "Customer Name",
                "Phone",
                "Email",
                "Address",
                "Items",
                "Total (INR)",
            ])
            for o in reversed(load_orders()):
                cust = o.get("customer") or {}
                items_str = "; ".join(
                    f"{i.get('name', '')} ({i.get('sku', '')}) x{i.get('qty', 1)}"
                    for i in (o.get("items") or [])
                )
                writer.writerow([
                    o.get("order_id", ""),
                    o.get("created_at", ""),
                    o.get("status", "Pending"),
                    o.get("payment_method", "COD"),
                    o.get("shipping_method", ""),
                    cust.get("name", ""),
                    cust.get("phone", ""),
                    cust.get("email", ""),
                    cust.get("address", ""),
                    items_str,
                    o.get("total", 0),
                ])
            body = buf.getvalue().encode("utf-8")
            fname = f"xtuti-orders-{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/" or path == "/index.html":
            return self._serve_file(os.path.join(STATIC_DIR, "index.html"))

        if path == "/admin" or path == "/admin/":
            return self._serve_file(os.path.join(STATIC_DIR, "admin.html"))

        if path.startswith("/media/"):
            rel_path = path[len("/media/"):].lstrip("/")
            safe_path = os.path.normpath(os.path.join(UPLOADED_IMG_DIR, rel_path))
            if not safe_path.startswith(os.path.normpath(UPLOADED_IMG_DIR)):
                self.send_error(403, "Forbidden")
                return
            return self._serve_file(safe_path)

        if path.startswith("/static/"):
            rel_path = path[len("/static/"):].lstrip("/")
            safe_path = os.path.normpath(os.path.join(STATIC_DIR, rel_path))
            if not safe_path.startswith(os.path.normpath(STATIC_DIR)):
                self.send_error(403, "Forbidden")
                return
            return self._serve_file(safe_path)

        self.send_error(404, "Not found")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/order":
            return self._handle_create_order()

        if path == "/api/admin/login":
            try:
                data = self._read_json()
            except (ValueError, json.JSONDecodeError):
                return self._send_json(400, {"error": "Invalid JSON"})
            user = str(data.get("username", "")).strip()
            pw = str(data.get("password", ""))
            pw_hash = hash_password(pw)
            matched = next(
                (a for a in load_admins() if hmac.compare_digest(a["username"], user) and hmac.compare_digest(a["password_hash"], pw_hash)),
                None,
            )
            if matched:
                return self._send_json(200, {"ok": True, "token": make_token(matched["username"]), "username": matched["username"]})
            return self._send_json(401, {"error": "Wrong username or password"})

        if path == "/api/admin/users":
            if not self._require_admin():
                return
            try:
                data = self._read_json()
            except (ValueError, json.JSONDecodeError):
                return self._send_json(400, {"error": "Invalid JSON"})
            user = str(data.get("username", "")).strip()
            pw = str(data.get("password", ""))
            if not user or len(pw) < 4:
                return self._send_json(400, {"error": "Username aur kam se kam 4-character password zaroori hai."})
            admins = load_admins()
            if any(a["username"].lower() == user.lower() for a in admins):
                return self._send_json(409, {"error": f"User '{user}' already exists."})
            admins.append({"username": user, "password_hash": hash_password(pw)})
            save_admins(admins)
            return self._send_json(201, {"users": [{"username": a["username"]} for a in admins]})

        if path == "/api/admin/products":
            if not self._require_admin():
                return
            return self._handle_add_product()

        if path == "/api/admin/bulk-csv":
            if not self._require_admin():
                return
            return self._handle_bulk_csv()

        if path == "/api/admin/bulk-images":
            if not self._require_admin():
                return
            return self._handle_bulk_images()

        if path == "/api/admin/categories":
            if not self._require_admin():
                return
            try:
                data = self._read_json()
            except (ValueError, json.JSONDecodeError):
                return self._send_json(400, {"error": "Invalid JSON"})
            name = str(data.get("name", "")).strip()
            if not name:
                return self._send_json(400, {"error": "Category name is required."})
            cats = load_categories()
            if any(c.lower() == name.lower() for c in cats):
                return self._send_json(409, {"error": f"Category '{name}' already exists."})
            cats.append(name)
            save_categories(cats)
            return self._send_json(201, {"categories": cats})

        self.send_error(404, "Not found")

    def do_PUT(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/admin/users":
            if not self._require_admin():
                return
            try:
                data = self._read_json()
            except (ValueError, json.JSONDecodeError):
                return self._send_json(400, {"error": "Invalid JSON"})
            user = str(data.get("username", "")).strip()
            pw = str(data.get("password", ""))
            if not user or len(pw) < 4:
                return self._send_json(400, {"error": "Username aur kam se kam 4-character password zaroori hai."})
            admins = load_admins()
            target = next((a for a in admins if a["username"] == user), None)
            if not target:
                return self._send_json(404, {"error": f"User '{user}' not found."})
            target["password_hash"] = hash_password(pw)
            save_admins(admins)
            return self._send_json(200, {"ok": True, "username": user})

        if parsed.path == "/api/admin/settings":
            if not self._require_admin():
                return
            try:
                data = self._read_json()
            except (ValueError, json.JSONDecodeError):
                return self._send_json(400, {"error": "Invalid JSON"})
            upi_id = str(data.get("upi_id", "")).strip()
            payee = str(data.get("upi_payee_name", "")).strip() or DEFAULT_SETTINGS["upi_payee_name"]
            fb_url = str(data.get("facebook_url", "")).strip() or DEFAULT_SETTINGS["facebook_url"]
            ig_url = str(data.get("instagram_url", "")).strip() or DEFAULT_SETTINGS["instagram_url"]
            if not upi_id or "@" not in upi_id:
                return self._send_json(400, {"error": "Valid UPI ID (with @) is required."})
            updated = {
                "upi_id": upi_id,
                "upi_payee_name": payee,
                "facebook_url": fb_url,
                "instagram_url": ig_url,
                "cod_enabled": bool(data.get("cod_enabled", False)),
            }
            save_settings(updated)
            return self._send_json(200, updated)

        if parsed.path == "/api/admin/categories":
            if not self._require_admin():
                return
            try:
                data = self._read_json()
            except (ValueError, json.JSONDecodeError):
                return self._send_json(400, {"error": "Invalid JSON"})
            old_name = str(data.get("old_name", "")).strip()
            new_name = str(data.get("new_name", "")).strip()
            if not old_name or not new_name:
                return self._send_json(400, {"error": "Both old_name and new_name are required."})
            cats = load_categories()
            cats = [new_name if c == old_name else c for c in cats]
            if new_name not in cats:
                cats.append(new_name)
            save_categories(cats)
            products = load_products()
            for p in products:
                if p.get("category") == old_name:
                    p["category"] = new_name
            save_products(products)
            return self._send_json(200, {"categories": cats})

        if parsed.path.startswith("/api/admin/orders/"):
            if not self._require_admin():
                return
            order_id = unquote(parsed.path[len("/api/admin/orders/"):]).strip()
            try:
                data = self._read_json()
            except (ValueError, json.JSONDecodeError):
                return self._send_json(400, {"error": "Invalid JSON"})
            new_status = str(data.get("status", "")).strip()
            if not new_status:
                return self._send_json(400, {"error": "Status is required."})
            orders = load_orders()
            target = next((o for o in orders if o.get("order_id") == order_id), None)
            if not target:
                return self._send_json(404, {"error": f"Order {order_id} not found"})
            target["status"] = new_status
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(ORDERS_FILE, "w", encoding="utf-8") as f:
                json.dump(orders, f, indent=2, ensure_ascii=False)
            return self._send_json(200, target)

        if parsed.path.startswith("/api/admin/orders/"):
            if not self._require_admin():
                return
            order_id = unquote(parsed.path[len("/api/admin/orders/"):]).strip()
            orders = load_orders()
            remaining = [o for o in orders if o.get("order_id") != order_id]
            if len(remaining) == len(orders):
                return self._send_json(404, {"error": f"Order {order_id} not found"})
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(ORDERS_FILE, "w", encoding="utf-8") as f:
                json.dump(remaining, f, indent=2, ensure_ascii=False)
            return self._send_json(200, {"deleted": order_id})

        if not parsed.path.startswith("/api/admin/products/"):
            self.send_error(404, "Not found")
            return
        if not self._require_admin():
            return

        sku = unquote(parsed.path[len("/api/admin/products/"):]).strip()
        try:
            data = self._read_json()
        except (ValueError, json.JSONDecodeError):
            return self._send_json(400, {"error": "Invalid JSON"})

        products = load_products()
        target = next((p for p in products if p["sku"].lower() == sku.lower()), None)
        if not target:
            return self._send_json(404, {"error": f"Product {sku} not found"})

        for field in ("name", "category", "short_description", "description"):
            if field in data and str(data[field]).strip():
                target[field] = str(data[field]).strip()
        if "price" in data:
            target["price"] = max(0, int(float(data["price"])))
        if "stock" in data:
            target["stock"] = max(0, int(data["stock"]))
            target["in_stock"] = target["stock"] > 0
        if "featured" in data:
            target["featured"] = bool(data["featured"])
        if data.get("image_data"):
            target["image"] = save_base64_image(data["image_data"], data.get("image_name", target["sku"]))

        save_products(products)
        return self._send_json(200, target)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/admin/users/"):
            if not self._require_admin():
                return
            user = unquote(parsed.path[len("/api/admin/users/"):]).strip()
            admins = load_admins()
            if len(admins) <= 1:
                return self._send_json(400, {"error": "Last admin user delete nahi kar sakte."})
            remaining = [a for a in admins if a["username"] != user]
            if len(remaining) == len(admins):
                return self._send_json(404, {"error": f"User '{user}' not found."})
            save_admins(remaining)
            return self._send_json(200, {"users": [{"username": a["username"]} for a in remaining]})

        if parsed.path.startswith("/api/admin/categories/"):
            if not self._require_admin():
                return
            name = unquote(parsed.path[len("/api/admin/categories/"):]).strip()
            cats = load_categories()
            remaining = [c for c in cats if c != name]
            if len(remaining) == len(cats):
                return self._send_json(404, {"error": f"Category '{name}' not found"})
            save_categories(remaining)
            return self._send_json(200, {"categories": remaining})

        if parsed.path.startswith("/api/admin/orders/"):
            if not self._require_admin():
                return
            order_id = unquote(parsed.path[len("/api/admin/orders/"):]).strip()
            orders = load_orders()
            remaining = [o for o in orders if o.get("order_id") != order_id]
            if len(remaining) == len(orders):
                return self._send_json(404, {"error": f"Order {order_id} not found"})
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(ORDERS_FILE, "w", encoding="utf-8") as f:
                json.dump(remaining, f, indent=2, ensure_ascii=False)
            return self._send_json(200, {"deleted": order_id})

        if not parsed.path.startswith("/api/admin/products/"):
            self.send_error(404, "Not found")
            return
        if not self._require_admin():
            return

        sku = unquote(parsed.path[len("/api/admin/products/"):]).strip()
        products = load_products()
        removed = [p for p in products if p["sku"].lower() == sku.lower()]
        if not removed:
            return self._send_json(404, {"error": f"Product {sku} not found"})

        remaining = [p for p in products if p["sku"].lower() != sku.lower()]
        save_products(remaining)

        used_images = {p.get("image") for p in remaining}
        for p in removed:
            img_url = p.get("image", "")
            if img_url in used_images:
                continue
            img_file = None
            if img_url.startswith("/media/"):
                img_file = os.path.join(UPLOADED_IMG_DIR, os.path.basename(img_url))
            elif img_url.startswith("/static/images/products/"):
                img_file = os.path.join(PRODUCTS_IMG_DIR, os.path.basename(img_url))
            if img_file and os.path.isfile(img_file):
                try:
                    os.remove(img_file)
                except OSError:
                    pass

        return self._send_json(200, {"deleted": sku, "remaining": len(remaining)})

    def _handle_add_product(self):
        try:
            data = self._read_json()
        except (ValueError, json.JSONDecodeError):
            return self._send_json(400, {"error": "Invalid JSON"})

        sku = str(data.get("sku", "")).strip()
        name = str(data.get("name", "")).strip()
        category = str(data.get("category", "")).strip() or "Home Decor & Vases"
        if not sku or not name:
            return self._send_json(400, {"error": "SKU and Product Name are required."})

        products = load_products()
        if any(p["sku"].lower() == sku.lower() for p in products):
            return self._send_json(409, {"error": f"SKU '{sku}' already exists."})

        image_path = str(data.get("image_url", "")).strip()
        if data.get("image_data"):
            image_path = save_base64_image(data["image_data"], data.get("image_name", sku))
        if not image_path:
            image_path = "/static/images/logo/xtuti-logo-square.png"

        stock = max(0, int(data.get("stock", 25) or 0))
        price = max(0, int(float(data.get("price", 0) or 0)))

        new_product = {
            "sku": sku,
            "name": name,
            "featured": bool(data.get("featured", False)),
            "short_description": str(data.get("short_description", "")).strip() or name,
            "description": str(data.get("description", "")).strip() or name,
            "in_stock": stock > 0,
            "stock": stock,
            "price": price,
            "category": category,
            "image": image_path,
        }
        products.insert(0, new_product)
        save_products(products)
        return self._send_json(201, new_product)

    def _handle_bulk_csv(self):
        try:
            data = self._read_json()
        except (ValueError, json.JSONDecodeError):
            return self._send_json(400, {"error": "Invalid JSON"})

        csv_text = str(data.get("csv_text", "")).strip()
        if not csv_text:
            return self._send_json(400, {"error": "CSV content is empty."})

        existing_images = os.listdir(PRODUCTS_IMG_DIR) if os.path.isdir(PRODUCTS_IMG_DIR) else []
        products = load_products()
        by_sku = {p["sku"].lower(): p for p in products}

        added = 0
        updated = 0
        reader = csv.DictReader(io.StringIO(csv_text))
        for row in reader:
            sku = (row.get("SKU") or row.get("sku") or "").strip()
            name = (row.get("Name") or row.get("name") or "").strip()
            if not sku or not name:
                continue

            raw_price = row.get("Regular price") or row.get("price") or "0"
            raw_stock = row.get("Stock") or row.get("stock") or "25"
            price = max(0, int(float(raw_price or 0)))
            stock = max(0, int(float(raw_stock or 0)))
            category = (row.get("Categories") or row.get("category") or "Home Decor & Vases").strip()
            short_desc = (row.get("Short description") or row.get("short_description") or name).strip()
            desc = (row.get("Description") or row.get("description") or short_desc).strip()
            featured = str(row.get("Is featured?") or row.get("featured") or "0").strip() in ("1", "true", "True")

            slug = slugify(name)
            sku_slug = slugify(sku)
            img = "/static/images/logo/xtuti-logo-square.png"
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                if f"{sku_slug}{ext}" in existing_images:
                    img = f"/static/images/products/{sku_slug}{ext}"
                    break
                if f"{slug}{ext}" in existing_images:
                    img = f"/static/images/products/{slug}{ext}"
                    break

            if sku.lower() in by_sku:
                target = by_sku[sku.lower()]
                target.update({
                    "name": name,
                    "featured": featured,
                    "short_description": short_desc,
                    "description": desc,
                    "in_stock": stock > 0,
                    "stock": stock,
                    "price": price,
                    "category": category,
                })
                updated += 1
            else:
                item = {
                    "sku": sku,
                    "name": name,
                    "featured": featured,
                    "short_description": short_desc,
                    "description": desc,
                    "in_stock": stock > 0,
                    "stock": stock,
                    "price": price,
                    "category": category,
                    "image": img,
                }
                products.append(item)
                by_sku[sku.lower()] = item
                added += 1

        save_products(products)
        return self._send_json(200, {"added": added, "updated": updated, "total": len(products)})

    def _handle_bulk_images(self):
        try:
            data = self._read_json()
        except (ValueError, json.JSONDecodeError):
            return self._send_json(400, {"error": "Invalid JSON"})

        images = data.get("images") or []
        if not images:
            return self._send_json(400, {"error": "No images provided."})

        os.makedirs(UPLOADED_IMG_DIR, exist_ok=True)
        products = load_products()
        by_sku = {slugify(p["sku"]): p for p in products}
        by_name = {slugify(p["name"]): p for p in products}

        uploaded = 0
        linked = 0
        for item in images:
            raw_name = str(item.get("name", "")).strip()
            data_url = str(item.get("data", "")).strip()
            if not raw_name or not data_url:
                continue

            base, ext = os.path.splitext(raw_name)
            ext = ext.lower() if ext.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"} else ".jpg"
            clean_base = slugify(base) or f"img-{uuid.uuid4().hex[:6]}"
            filename = f"{clean_base}{ext}"

            b64_data = data_url.split(",", 1)[1] if "," in data_url else data_url
            out_path = os.path.join(UPLOADED_IMG_DIR, filename)
            with open(out_path, "wb") as f:
                f.write(base64.b64decode(b64_data))
            uploaded += 1

            img_url = f"/media/{filename}"
            target = by_sku.get(clean_base) or by_name.get(clean_base)
            if target:
                target["image"] = img_url
                linked += 1

        if linked:
            save_products(products)
        return self._send_json(200, {"uploaded": uploaded, "linked": linked})

    def _handle_create_order(self):
        try:
            data = self._read_json()
        except (ValueError, json.JSONDecodeError):
            return self._send_json(400, {"error": "Invalid JSON payload"})

        customer = data.get("customer") or {}
        items = data.get("items") or []
        shipping_method = str(data.get("shipping_method", "")).strip()
        if not shipping_method:
            return self._send_json(400, {"error": "Shipping method is required."})

        is_pickup = "pickup from store" in shipping_method.lower()
        if not str(customer.get("name", "")).strip() or not str(customer.get("phone", "")).strip() or (not is_pickup and not str(customer.get("address", "")).strip()) or not items:
            return self._send_json(
                400, {"error": "Name, phone number, delivery address, and at least one item are required."}
            )

        products_by_sku = {p["sku"]: p for p in load_products()}
        verified_items = []
        total = 0
        for item in items:
            sku = item.get("sku")
            qty = max(1, int(item.get("qty", 1)))
            product = products_by_sku.get(sku)
            if not product:
                continue
            line_total = product["price"] * qty
            total += line_total
            verified_items.append({
                "sku": sku,
                "name": product["name"],
                "price": product["price"],
                "qty": qty,
                "line_total": line_total,
            })

        if not verified_items:
            return self._send_json(400, {"error": "No valid products in order."})

        sku_part = "_".join(i["sku"] for i in verified_items[:3])
        if len(verified_items) > 3:
            sku_part += f"_{len(verified_items) - 3}MORE"
        ist = timezone(timedelta(hours=5, minutes=30))
        stamp = datetime.now(ist).strftime("%Y%m%d-%H%M%S")
        order_id = f"{sku_part}-{stamp}-{uuid.uuid4().hex[:4].upper()}"
        payment_method = str(data.get("payment_method", "UPI")).strip() or "UPI"
        if payment_method.upper() == "COD" and not load_settings().get("cod_enabled", False):
            return self._send_json(400, {"error": "Cash on Delivery is currently disabled."})
        order_record = {
            "order_id": order_id,
            "created_at": datetime.now(ist).isoformat(),
            "status": "Pending",
            "payment_method": payment_method,
            "shipping_method": shipping_method,
            "customer": {
                "name": str(customer.get("name", "")).strip(),
                "phone": str(customer.get("phone", "")).strip(),
                "email": str(customer.get("email", "")).strip(),
                "address": str(customer.get("address", "")).strip(),
                "notes": str(customer.get("notes", "")).strip(),
            },
            "items": verified_items,
            "total": total,
        }
        save_order(order_record)
        return self._send_json(
            201,
            {
                "order_id": order_id,
                "total": total,
                "payment_method": payment_method,
                "shipping_method": shipping_method,
                "status": "received",
            },
        )


def main():
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), StoreHandler)
    print(f"Xtuti store running on http://0.0.0.0:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
