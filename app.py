from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import qrcode
import barcode
from barcode.writer import ImageWriter
from pathlib import Path
import uuid
import os

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY", "qr-barcode-project-key"
)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "database" / "products.db"
CODE_DIR = BASE_DIR / "static" / "codes"

PUBLIC_BASE_URL = os.environ.get(
    "PUBLIC_BASE_URL",
    "https://fredrica-qr-generator.onrender.com"
).rstrip("/")

CODE_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_database():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_name TEXT NOT NULL,
            product_id TEXT NOT NULL,
            price TEXT,
            description TEXT,
            qr_image TEXT,
            barcode_image TEXT
        )
    """)
    conn.commit()
    conn.close()


def product_public_url(product_id):
    return f"{PUBLIC_BASE_URL}/product/{product_id}"


def generate_qr(image_name, product_url):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4
    )
    qr.add_data(product_url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    image.save(CODE_DIR / image_name)


def generate_barcode(image_name, product_url):
    code_class = barcode.get_barcode_class("code128")
    code = code_class(product_url, writer=ImageWriter())

    output_base = CODE_DIR / Path(image_name).stem

    saved_path = code.save(
        str(output_base),
        options={
            "module_width": 0.30,
            "module_height": 25,
            "quiet_zone": 6,
            "font_size": 10,
            "text_distance": 5,
            "write_text": True
        }
    )
    return Path(saved_path).name


initialize_database()


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        name = request.form.get("product_name", "").strip()
        product_id = request.form.get("product_id", "").strip()
        price = request.form.get("price", "").strip()
        description = request.form.get("description", "").strip()
        code_type = request.form.get("code_type", "both")

        if not name or not product_id:
            flash("Product name and ID are required.")
            return redirect(url_for("index"))

        if code_type not in ("qr", "barcode", "both"):
            flash("Invalid code type.")
            return redirect(url_for("index"))

        conn = get_db()

        existing = conn.execute(
            "SELECT id FROM products WHERE product_id = ?",
            (product_id,)
        ).fetchone()

        if existing:
            conn.close()
            flash("This Product ID already exists.")
            return redirect(url_for("index"))

        qr_image = ""
        barcode_image = ""
        filename = uuid.uuid4().hex

        try:
            # Insert first to obtain the permanent database ID.
            cursor = conn.execute("""
                INSERT INTO products
                (product_name, product_id, price, description,
                 qr_image, barcode_image)
                VALUES (?, ?, ?, ?, '', '')
            """, (name, product_id, price, description))

            database_id = cursor.lastrowid
            product_url = product_public_url(database_id)

            if code_type in ("qr", "both"):
                qr_image = filename + "_qr.png"
                generate_qr(qr_image, product_url)

            if code_type in ("barcode", "both"):
                barcode_image = generate_barcode(
                    filename + "_barcode.png",
                    product_url
                )

            conn.execute("""
                UPDATE products
                SET qr_image = ?, barcode_image = ?
                WHERE id = ?
            """, (qr_image, barcode_image, database_id))

            conn.commit()

        except Exception as error:
            conn.rollback()

            for image_name in (qr_image, barcode_image):
                if image_name:
                    image_path = CODE_DIR / image_name
                    if image_path.is_file():
                        image_path.unlink()

            conn.close()
            flash("Code generation failed: " + str(error))
            return redirect(url_for("index"))

        conn.close()
        flash("Product registered and website-linked codes generated!")
        return redirect(url_for("index"))

    search = request.args.get("search", "").strip()
    conn = get_db()

    products = conn.execute("""
        SELECT * FROM products
        WHERE product_name LIKE ?
           OR product_id LIKE ?
        ORDER BY id DESC
    """, (f"%{search}%", f"%{search}%")).fetchall()

    total_products = conn.execute(
        "SELECT COUNT(*) FROM products"
    ).fetchone()[0]

    total_qr = conn.execute("""
        SELECT COUNT(*) FROM products
        WHERE COALESCE(qr_image, '') != ''
    """).fetchone()[0]

    total_barcodes = conn.execute("""
        SELECT COUNT(*) FROM products
        WHERE COALESCE(barcode_image, '') != ''
    """).fetchone()[0]

    recent_products = conn.execute("""
        SELECT * FROM products
        ORDER BY id DESC LIMIT 5
    """).fetchall()

    conn.close()

    return render_template(
        "index.html",
        products=products,
        search=search,
        total_products=total_products,
        total_qr=total_qr,
        total_barcodes=total_barcodes,
        recent_products=recent_products
    )


@app.route("/product/<int:product_id>")
def product_page(product_id):
    conn = get_db()

    product = conn.execute(
        "SELECT * FROM products WHERE id = ?",
        (product_id,)
    ).fetchone()

    conn.close()

    if not product:
        return render_template("product.html", product=None), 404

    return render_template("product.html", product=product)


@app.route("/edit/<int:product_id>", methods=["GET", "POST"])
def edit_product(product_id):
    conn = get_db()

    product = conn.execute(
        "SELECT * FROM products WHERE id = ?",
        (product_id,)
    ).fetchone()

    if not product:
        conn.close()
        flash("Product not found.")
        return redirect(url_for("index"))

    if request.method == "POST":
        name = request.form.get("product_name", "").strip()
        new_id = request.form.get("product_id", "").strip()
        price = request.form.get("price", "").strip()
        description = request.form.get("description", "").strip()

        if not name or not new_id:
            conn.close()
            flash("Product name and ID are required.")
            return redirect(url_for(
                "edit_product", product_id=product_id
            ))

        existing = conn.execute(
            "SELECT id FROM products WHERE product_id = ? AND id != ?",
            (new_id, product_id)
        ).fetchone()

        if existing:
            conn.close()
            flash("This Product ID already exists.")
            return redirect(url_for(
                "edit_product", product_id=product_id
            ))

        qr_image = product["qr_image"] or ""
        barcode_image = product["barcode_image"] or ""
        product_url = product_public_url(product_id)

        try:
            if qr_image:
                generate_qr(qr_image, product_url)

            if barcode_image:
                barcode_image = generate_barcode(
                    barcode_image, product_url
                )

            conn.execute("""
                UPDATE products
                SET product_name = ?, product_id = ?,
                    price = ?, description = ?, qr_image = ?, barcode_image = ?
                WHERE id = ?
            """, (
                name, new_id, price, description,
                qr_image, barcode_image, product_id
            ))

            conn.commit()

        except Exception as error:
            conn.rollback()
            conn.close()
            flash("Update failed: " + str(error))
            return redirect(url_for(
                "edit_product", product_id=product_id
            ))

        conn.close()
        flash("Product updated successfully!")
        return redirect(url_for("index"))

    conn.close()
    return render_template("edit.html", product=product)


@app.route("/delete/<int:product_id>", methods=["POST"])
def delete_product(product_id):
    conn = get_db()

    product = conn.execute(
        "SELECT * FROM products WHERE id = ?",
        (product_id,)
    ).fetchone()

    if not product:
        conn.close()
        flash("Product not found.")
        return redirect(url_for("index"))

    conn.execute(
        "DELETE FROM products WHERE id = ?",
        (product_id,)
    )

    conn.commit()
    conn.close()

    for image_name in (product["qr_image"], product["barcode_image"]):
        if image_name:
            image_path = CODE_DIR / image_name
            if image_path.is_file():
                image_path.unlink()

    flash("Product deleted successfully!")
    return redirect(url_for("index"))


if __name__ == "__main__":
    initialize_database()
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
