import sqlite3
import uuid
import os
import time
import hashlib
import qrcode

from flask import Flask, render_template, request, redirect, session, flash, send_file
from werkzeug.security import generate_password_hash, check_password_hash

from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import A4
from io import BytesIO

app = Flask(__name__)
app.secret_key = "secret123"


# -----------------------------
# DATABASE
# -----------------------------
# -----------------------------
# DATABASE
# -----------------------------
def get_db():
    conn = sqlite3.connect("database.db")
    conn.row_factory = sqlite3.Row
    return conn


# -----------------------------
# INIT DB
# -----------------------------
def init_db():
    conn = get_db()

    # Users Table
    conn.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT
    )
    """)

    # Buses Table
    conn.execute("""
    CREATE TABLE IF NOT EXISTS buses(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bus_no TEXT,
        route TEXT,
        fare INTEGER
    )
    """)

    # Bookings Table
    conn.execute("""
    CREATE TABLE IF NOT EXISTS bookings(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        bus_id INTEGER,
        seat_no TEXT,
        ticket_no TEXT UNIQUE
    )
    """)

    conn.commit()

    # Insert sample buses only once
    buses = conn.execute("SELECT * FROM buses").fetchall()

    if len(buses) == 0:
        conn.executemany("""
        INSERT INTO buses(bus_no, route, fare)
        VALUES (?, ?, ?)
        """, [
            ("BUS101", "Hyderabad-Vijayawada", 450),
            ("BUS102", "Hyderabad-Warangal", 250),
            ("BUS103", "Hyderabad-Karimnagar", 300),
            ("BUS104", "Vijayawada-Hyderabad", 950)
        ])
        conn.commit()

    conn.close()
# -----------------------------
# HOME
# -----------------------------
@app.route("/")
def home():
    return render_template("index.html")


# -----------------------------
# REGISTER
# -----------------------------
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = generate_password_hash(request.form["password"])

        conn = get_db()

        # ✅ check properly first
        user = conn.execute(
            "SELECT * FROM users WHERE email=?",
            (email,)
        ).fetchone()

        if user:
            conn.close()
            flash("Email already exists ❌")
            return redirect("/register")

        try:
            conn.execute("""
                INSERT INTO users(name,email,password)
                VALUES(?,?,?)
            """, (name, email, password))
            conn.commit()

        except Exception as e:
            conn.close()
            return f"Database error: {str(e)}"

        conn.close()

        flash("Registration Successful 🎉 Please login")
        return redirect("/login")

    return render_template("register.html")
# LOGIN
# -----------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db()

        user = conn.execute("""
            SELECT * FROM users WHERE email=?
        """, (email,)).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            return redirect("/dashboard")

        return "Invalid Credentials"

    return render_template("login.html")


# -----------------------------
# DASHBOARD
# -----------------------------
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()
    buses = conn.execute("SELECT * FROM buses").fetchall()
    conn.close()

    return render_template("dashboard.html", buses=buses)


# -----------------------------
@app.route("/seats/<int:bus_id>")
def seats(bus_id):

    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    booked = conn.execute("""
        SELECT seat_no
        FROM bookings
        WHERE bus_id=?
    """, (bus_id,)).fetchall()

    conn.close()

    booked_seats = [row["seat_no"] for row in booked]

    return render_template(
        "seats.html",
        bus_id=bus_id,
        booked_seats=booked_seats
    )
# BOOK TICKET (NO PAYMENT)
# -----------------------------
@app.route("/book/<int:bus_id>/<seat_no>")
def book(bus_id, seat_no):

    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    # ❌ prevent duplicate seat booking
    existing = conn.execute("""
        SELECT * FROM bookings
        WHERE bus_id=? AND seat_no=?
    """, (bus_id, seat_no)).fetchone()

    if existing:
        return "Seat already booked ❌"

    ticket_no = str(uuid.uuid4())[:8]

    conn.execute("""
        INSERT INTO bookings(user_id, bus_id, seat_no, ticket_no)
        VALUES (?,?,?,?)
    """, (session["user_id"], bus_id, seat_no, ticket_no))

    conn.commit()
    conn.close()

    flash("✅ Ticket Booked Successfully!")
    return redirect("/tickets")

# -----------------------------
# MY TICKETS
# -----------------------------
@app.route("/tickets")
def tickets():

    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    tickets = conn.execute("""
        SELECT bookings.ticket_no, buses.bus_no, buses.route, buses.fare
        FROM bookings
        JOIN buses ON bookings.bus_id = buses.id
        WHERE bookings.user_id=?
    """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template("tickets.html", tickets=tickets)


# -----------------------------
# VIEW TICKET
# -----------------------------
@app.route("/view_ticket/<ticket_no>")
def view_ticket(ticket_no):

    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    ticket = conn.execute("""
        SELECT bookings.ticket_no, buses.bus_no, buses.route, buses.fare
        FROM bookings
        JOIN buses ON bookings.bus_id = buses.id
        WHERE bookings.ticket_no=? AND bookings.user_id=?
    """, (ticket_no, session["user_id"])).fetchone()

    conn.close()

    if not ticket:
        return "Ticket not found"

    return render_template("view_ticket.html", ticket=ticket)


# -----------------------------
# DOWNLOAD PDF TICKET
# -----------------------------
@app.route("/download_ticket/<ticket_no>")
def download_ticket(ticket_no):

    if "user_id" not in session:
        return redirect("/login")

    conn = get_db()

    ticket = conn.execute("""
        SELECT bookings.ticket_no, buses.bus_no, buses.route, buses.fare
        FROM bookings
        JOIN buses ON bookings.bus_id = buses.id
        WHERE bookings.ticket_no=?
    """, (ticket_no,)).fetchone()

    conn.close()

    if not ticket:
        return "Ticket not found"

    pdf_folder = os.path.join("static", "pdf")
    os.makedirs(pdf_folder, exist_ok=True)

    pdf_path = os.path.join(pdf_folder, f"{ticket_no}.pdf")

    doc = SimpleDocTemplate(pdf_path, pagesize=A4)
    styles = getSampleStyleSheet()

    content = []

    content.append(Paragraph("BUS TICKET", styles["Title"]))
    content.append(Spacer(1, 12))

    content.append(Paragraph(f"Ticket No: {ticket['ticket_no']}", styles["Normal"]))
    content.append(Paragraph(f"Bus No: {ticket['bus_no']}", styles["Normal"]))
    content.append(Paragraph(f"Route: {ticket['route']}", styles["Normal"]))
    content.append(Paragraph(f"Fare: ₹{ticket['fare']}", styles["Normal"]))

    # QR
    qr_img = qrcode.make(ticket_no)
    buffer = BytesIO()
    qr_img.save(buffer, format="PNG")
    buffer.seek(0)

    content.append(RLImage(buffer, width=120, height=120))

    doc.build(content)

    return send_file(pdf_path, as_attachment=True)


# -----------------------------
# LOGOUT
# -----------------------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# -----------------------------
# RUN APP
# -----------------------------
if __name__ == "__main__":
    init_db()
    app.run(debug=True)