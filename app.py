
from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import qrcode
import barcode
from barcode.writer import ImageWriter
from pathlib import Path
import uuid
import os

app = Flask(__name__)
app.secret_key = "qr-barcode-project-key"

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "database" / "products.db"
CODE_DIR = BASE_DIR / "static" / "codes"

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

        filename = uuid.uuid4().hex
        qr_image = ""
        barcode_image = ""

        product_data = (
            f"Product Name: {name}\n"
            f"Product ID: {product_id}\n"
            f"Price: {price}\n"
            f"Description: {description}"
        )

        if code_type in ("qr", "both"):
            qr = qrcode.make(product_data)
            qr_image = filename + "_qr.png"
            qr.save(CODE_DIR / qr_image)

        if code_type in ("barcode", "both"):
            try:
                code_class = barcode.get_barcode_class("code128")
                code = code_class(product_id, writer=ImageWriter())
                barcode_image = filename + "_barcode.png"
                code.save(str(CODE_DIR / (filename + "_barcode")))
            except Exception as error:
                conn.close()
                flash("Barcode error: " + str(error))
                return redirect(url_for("index"))

        conn.execute("""
            INSERT INTO products
            (product_name, product_id, price, description,
             qr_image, barcode_image)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            name, product_id, price, description,
            qr_image, barcode_image
        ))

        conn.commit()
        conn.close()

        flash("Product and code generated successfully!")
        return redirect(url_for("index"))
    search = request.args.get("search", "").strip()

    conn = get_db()

    products = conn.execute("""
        SELECT * FROM products
        WHERE product_name LIKE ?
           OR product_id LIKE ?
        ORDER BY id DESC
    """, (f"%{search}%", f"%{search}%")).fetchall()

    # DASHBOARD_DATABASE_STATS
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
        ORDER BY id DESC
        LIMIT 5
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
            return redirect(url_for("edit_product", product_id=product_id))

        existing = conn.execute(
            "SELECT id FROM products WHERE product_id = ? AND id != ?",
            (new_id, product_id)
        ).fetchone()

        if existing:
            conn.close()
            flash("This Product ID already exists.")
            return redirect(url_for("edit_product", product_id=product_id))

        product_data = (
            f"Product Name: {name}\n"
            f"Product ID: {new_id}\n"
            f"Price: {price}\n"
            f"Description: {description}"
        )

        if product["qr_image"]:
            qr = qrcode.make(product_data)
            qr.save(CODE_DIR / product["qr_image"])

        if product["barcode_image"]:
            code_class = barcode.get_barcode_class("code128")
            code = code_class(new_id, writer=ImageWriter())
            barcode_base = CODE_DIR / Path(product["barcode_image"]).stem
            code.save(str(barcode_base))

        conn.execute("""
            UPDATE products
            SET product_name = ?, product_id = ?,
                price = ?, description = ?
            WHERE id = ?
        """, (name, new_id, price, description, product_id))

        conn.commit()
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

