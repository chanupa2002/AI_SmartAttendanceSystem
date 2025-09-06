import tkinter as tk
from tkinter import filedialog, messagebox
from ttkbootstrap import Style, ttk
from PIL import Image, ImageTk, Image
import shutil
import os
import mysql.connector
from mysql.connector import Error
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.units import mm
import smtplib
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email import encoders
import tkinter.font as tkfont

# --- Configuration ---
DB_HOST = 'localhost'
DB_NAME = 'gov'
DB_USER = 'root'
DB_PASSWORD = 'Athsara@123'
path = 'photos'
current_month = None

# Globals used for report window and send-slip buttons
report_win = None
item_buttons = {}  # maps tree item_id -> button
tree = None
tree_details = None

PDF_DIR = "salary_slips"
os.makedirs(PDF_DIR, exist_ok=True)

# ---------- Font Helpers ----------
def get_preferred_font(*names, fallback=("Segoe UI", "Helvetica", "Arial")):
    """Return the first installed font from names, otherwise a sensible fallback."""
    available = set(tkfont.families())
    for n in names + fallback:
        if n in available:
            return n
    return "TkDefaultFont"

# Will be set after root init
FONT_HEAD = None
FONT_SUB  = None
FONT_BODY = None
FONT_BUTTON = None

# ---------- Database & Logic Functions ----------
def upload_image(name, age, phone, username, password, hr_salary):
    file_path = filedialog.askopenfilename()
    if file_path:
        filename = os.path.basename(file_path)
        new_filename = f"{name}{os.path.splitext(filename)[1]}"
        destination = os.path.join(path, new_filename)

        if name and age.isdigit() and phone and username and password and hr_salary.replace('.', '', 1).isdigit():
            try:
                if not os.path.exists(path):
                    os.makedirs(path)
                shutil.copy(file_path, destination)
                insert_into_database(name, int(age), phone, new_filename, username, password, float(hr_salary))
                messagebox.showinfo("Success", f"Image uploaded successfully as {new_filename}.")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to upload image: {e}")
        else:
            messagebox.showerror("Error", "Please fill in all fields correctly.")

def insert_into_database(name, age, phone, photo_filename, username, password, hr_salary):
    con = None
    try:
        con = mysql.connector.connect(host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASSWORD)
        if con.is_connected():
            cursor = con.cursor()
            query = """
                INSERT INTO user (name, age, phone, photo, username, password, hrSalary) 
                VALUES (%s, %s, %s, %s, %s, %s, %s);
            """
            cursor.execute(query, (name, age, phone, photo_filename, username, password, hr_salary))
            con.commit()
    except Error as e:
        print(f"Database error: {e}")
    finally:
        if con and con.is_connected():
            cursor.close()
            con.close()

def fetch_attendance_summary(month):
    """
    Returns list of rows: (username, name, min_fatime, max_latime, hrSalary)
    """
    con = None
    try:
        con = mysql.connector.connect(host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASSWORD)
        if con.is_connected():
            cursor = con.cursor()
            query = """
                SELECT u.username, u.name, MIN(a.fatime), MAX(a.latime), u.hrSalary
                FROM attendance a
                JOIN user u ON a.username = u.username
                WHERE DATE_FORMAT(STR_TO_DATE(a.date, '%Y-%m-%d'), '%m') = %s
                GROUP BY u.username, u.name, u.hrSalary;
            """
            month_str = f"{int(month):02d}"
            cursor.execute(query, (month_str,))
            return cursor.fetchall()
    except Error as e:
        print(f"Database error: {e}")
        return []
    finally:
        if con and con.is_connected():
            cursor.close()
            con.close()

def calculate_hours(fatime, latime):
    try:
        fatime_dt = datetime.strptime(str(fatime), "%H:%M:%S") if isinstance(fatime, str) else fatime
        latime_dt = datetime.strptime(str(latime), "%H:%M:%S") if isinstance(latime, str) else latime
        duration = latime_dt - fatime_dt
        return duration.total_seconds() / 3600
    except Exception as e:
        print(f"Error calculating hours: {e}")
        return 0

def fetch_user_details(username):
    global current_month
    con = None
    try:
        con = mysql.connector.connect(host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASSWORD)
        if con.is_connected():
            cursor = con.cursor()
            query = """
                SELECT date, fatime, latime 
                FROM attendance
                WHERE username = %s AND DATE_FORMAT(STR_TO_DATE(date, '%Y-%m-%d'), '%m') = %s
                ORDER BY date;
            """
            month_str = f"{int(current_month):02d}" if current_month else None
            cursor.execute(query, (username, month_str))
            return cursor.fetchall()
    except Error as e:
        print(f"Database error: {e}")
        return []
    finally:
        if con and con.is_connected():
            cursor.close()
            con.close()

# ---------- Salary Slip PDF & Email ----------
def generate_pdf(emp_name, username, total_hours, monthly_pay, month):
    filename = os.path.join(PDF_DIR, f"{emp_name}_{month}_salary_slip.pdf")
    month_name = datetime(1900, month, 1).strftime('%B')
    generated_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    c = canvas.Canvas(filename, pagesize=A4)
    width, height = A4

    # Header bar
    c.setFillColorRGB(0.10, 0.38, 0.71)
    c.rect(0, height - 70, width, 70, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(30, height - 45, "Smart Attendance + HR")
    c.setFont("Helvetica", 11)
    c.drawRightString(width - 30, height - 40, "Salary Slip")

    # Info Card
    card_x = 25
    card_y = height - 120 - 120
    card_w = width - 50
    card_h = 120
    c.setFillColorRGB(0.97, 0.98, 1.00)
    c.roundRect(card_x, height - 120 - 10, card_w, 90, 10, fill=1, stroke=0)

    # Details Table
    table_top = height - 250
    left_col_x = 30
    right_col_x = width/2 + 10
    line_height = 20

    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(30, height - 135, "Employee Details")

    c.setFont("Helvetica", 11)
    fields_left = [("Employee Name", emp_name),
                   ("Username", username),
                   ("Month", month_name)]
    fields_right = [("Total Hours Worked", f"{total_hours} hrs"),
                    ("Monthly Pay", f"Rs. {monthly_pay:.2f}"),
                    ("Generated On", generated_time)]

    y = table_top + 60
    for label, val in fields_left:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(left_col_x, y, f"{label}:")
        c.setFont("Helvetica", 11)
        c.drawString(left_col_x + 150, y, f"{val}")
        y -= line_height

    y = table_top + 60
    for label, val in fields_right:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(right_col_x, y, f"{label}:")
        c.setFont("Helvetica", 11)
        c.drawString(right_col_x + 150, y, f"{val}")
        y -= line_height

    # Footer
    c.setFont("Helvetica-Oblique", 9)
    c.setFillColor(colors.grey)
    c.drawCentredString(width/2, 18, "This is a system-generated document. No signature required.")

    c.save()
    return filename

def send_email(receiver_email, pdf_file, emp_name):
    sender_email = "y2s2spg@gmail.com"  # Replace with your test email
    sender_password = "mpwc gvkq lojh fkmh"  # Replace with app password

    msg = MIMEMultipart()
    msg["From"] = sender_email
    msg["To"] = receiver_email
    msg["Subject"] = "Your Salary Slip"

    body = (
        f"Hello {emp_name},\n\n"
        f"Please find attached your salary slip.\n\n"
        f"Regards,\nHR Department"
    )
    msg.attach(MIMEText(body, "plain"))

    with open(pdf_file, "rb") as f:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(f.read())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f"attachment; filename={os.path.basename(pdf_file)}")
        msg.attach(part)

    try:
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, receiver_email, msg.as_string())
        server.quit()
        messagebox.showinfo("Success", f"Salary slip sent to {receiver_email}")
    except Exception as e:
        messagebox.showerror("Error", f"Email failed: {str(e)}")

def open_salary_slip(emp_name, username, total_hours, monthly_pay, month):
    slip_win = tk.Toplevel(report_win if report_win else root)
    slip_win.title("Salary Slip")
    slip_win.geometry("460x420")
    slip_win.configure(bg="white")

    # Header
    header = tk.Frame(slip_win, bg="#1b74c9")
    header.pack(fill="x")
    tk.Label(
        header, text="Salary Slip",
        font=(FONT_HEAD, 18, "bold"),
        bg="#1b74c9", fg="white", pady=10
    ).pack(pady=2)

    # Body (nice two-column grid)
    body = tk.Frame(slip_win, bg="white")
    body.pack(fill="both", expand=True, padx=20, pady=16)

    month_name = datetime(1900, month, 1).strftime('%B')
    generated_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    details = [
        ("Employee Name", emp_name),
        ("Username", username),
        ("Month", month_name),
        ("Total Hours Worked", f"{total_hours} hrs"),
        ("Monthly Pay", f"Rs. {monthly_pay:.2f}"),
        ("Generated On", generated_time),
    ]

    for i, (label, value) in enumerate(details):
        l = tk.Label(body, text=label, font=(FONT_BODY, 11, "bold"), bg="white", anchor="w")
        v = tk.Label(body, text=value, font=(FONT_BODY, 11), bg="white", anchor="w")
        l.grid(row=i, column=0, sticky="w", pady=6, padx=(4, 16))
        v.grid(row=i, column=1, sticky="w", pady=6)

    # Actions
    btns = tk.Frame(slip_win, bg="white")
    btns.pack(pady=10)
    pdf_file = generate_pdf(emp_name, username, total_hours, monthly_pay, month)
    ttk.Button(btns, text="Send Slip", bootstyle="success", command=lambda: send_email(username, pdf_file, emp_name)).grid(row=0, column=0, padx=8)
    ttk.Button(btns, text="Open PDF", bootstyle="secondary", command=lambda: os.startfile(pdf_file) if os.name == "nt" else os.system(f'open "{pdf_file}"')).grid(row=0, column=1, padx=8)
    ttk.Button(btns, text="Close", bootstyle="light", command=slip_win.destroy).grid(row=0, column=2, padx=8)

# ---------- Report Window Functions ----------
def clear_item_buttons():
    global item_buttons
    for btn in item_buttons.values():
        try:
            btn.destroy()
        except:
            pass
    item_buttons = {}

def reposition_buttons(event=None):
    """
    Keep the 'Print' buttons centered in their 'action' cells,
    with extra vertical spacing to avoid overlap.
    """
    if not tree:
        return
    tree.update_idletasks()
    EXTRA_Y = 8  # extra top/bottom padding between buttons
    for item_id, btn in list(item_buttons.items()):
        try:
            bbox = tree.bbox(item_id, 'action')
            if bbox and len(bbox) == 4:
                x, y, w, h = bbox
                btn.place(in_=tree, x=x + w/2, y=y + h/2 + EXTRA_Y, anchor="center")
            else:
                btn.place_forget()
        except:
            btn.place_forget()

def open_registration_window():
    reg = tk.Toplevel(root)
    reg.title("Register Employee")
    reg.geometry("420x460")

    header = tk.Frame(reg, bg="#1b74c9")
    header.pack(fill="x")
    tk.Label(header, text="Register Employee", font=(FONT_HEAD, 16, "bold"),
             bg="#1b74c9", fg="white", pady=10).pack(pady=2)

    form = tk.Frame(reg, bg="white")
    form.pack(fill="both", expand=True, padx=16, pady=16)

    entries = {}
    labels = ["Name", "Age", "Phone", "Username", "Password", "Hourly Salary"]
    for i, label in enumerate(labels):
        tk.Label(form, text=label, font=(FONT_BODY, 11, "bold"), bg="white").grid(row=i, column=0, sticky="w", pady=6)
        entry = tk.Entry(form, show="*" if label == "Password" else "", font=(FONT_BODY, 11))
        entry.grid(row=i, column=1, sticky="ew", pady=6, padx=(10, 0))
        entries[label.lower().replace(" ", "_")] = entry

    form.grid_columnconfigure(1, weight=1)

    ttk.Button(form, text="Upload Image & Save", bootstyle="success", command=lambda: upload_image(
        entries["name"].get(), entries["age"].get(), entries["phone"].get(),
        entries["username"].get(), entries["password"].get(), entries["hourly_salary"].get())
    ).grid(row=len(labels), column=0, columnspan=2, pady=16, sticky="e")

def open_report_window():
    global report_win, tree, tree_details
    report_win = tk.Toplevel(root)
    report_win.title("Attendance Report")
    report_win.geometry("1120x660")

    # Top bar
    topbar = tk.Frame(report_win, bg="#f6f9ff")
    topbar.pack(fill="x", padx=10, pady=(10, 6))
    tk.Label(topbar, text="Attendance Report", bg="#f6f9ff", fg="#1b74c9",
             font=(FONT_HEAD, 18, "bold")).pack(side="left", padx=6)

    # Month buttons
    months = [("January", 1), ("February", 2), ("March", 3), ("April", 4), ("May", 5),
              ("June", 6), ("July", 7), ("August", 8), ("September", 9),
              ("October", 10), ("November", 11), ("December", 12)]

    btn_frame = tk.Frame(report_win, bg="white")
    btn_frame.pack(pady=10, anchor="w", fill="x", padx=10)
    for name, num in months:
        ttk.Button(btn_frame, text=name, width=10, bootstyle="info-outline",
                   command=lambda m=num: show_monthly_summary(m)).pack(side="left", padx=4, pady=4)

    # Tables area
    top_frame = tk.Frame(report_win, bg="white")
    top_frame.pack(fill="both", expand=False, padx=10, pady=(6, 0))

    columns = ("username", "name", "total_hours", "monthly_pay", "action")
    tree = ttk.Treeview(top_frame, columns=columns, show="headings", height=8)

    headings = {
        "username": "Username",
        "name": "Name",
        "total_hours": "Total Hours",
        "monthly_pay": "Monthly Pay",
        "action": "Action"
    }
    widths = {"username": 160, "name": 260, "total_hours": 140, "monthly_pay": 180, "action": 140}
    anchors = {"username": "center", "name": "w", "total_hours": "center", "monthly_pay": "center", "action": "center"}

    for col in columns:
        tree.heading(col, text=headings[col])
        tree.column(col, width=widths[col], anchor=anchors[col], stretch=False)

    # vertical scrollbar with reposition callback
    vsb = ttk.Scrollbar(top_frame, orient="vertical",
                        command=lambda *args: (tree.yview(*args), report_win.after(10, reposition_buttons)))
    tree.configure(yscrollcommand=vsb.set)

    tree.pack(side="left", fill="both", expand=True)
    vsb.pack(side="right", fill="y")

    # Make rows taller for better button spacing
    style.configure("Treeview", rowheight=36)
    style.configure("Treeview.Heading", font=(FONT_BODY, 11, "bold"))

    # Reposition on interactions
    tree.bind("<Configure>", reposition_buttons)
    tree.bind("<ButtonRelease-1>", reposition_buttons)
    tree.bind("<Motion>", reposition_buttons)
    tree.bind("<MouseWheel>", lambda e: report_win.after(10, reposition_buttons))
    report_win.bind("<Configure>", reposition_buttons)

    # Details table
    detail_frame = tk.Frame(report_win, bg="white")
    detail_frame.pack(pady=10, fill="both", expand=True, padx=10)

    tree_details = ttk.Treeview(detail_frame, columns=("date", "fatime", "latime"), show="headings", height=8)
    for col in ("date", "fatime", "latime"):
        tree_details.heading(col, text=col.capitalize())
        tree_details.column(col, width=350, anchor="center")
    tree_details.pack(fill="both", expand=True)

    # Hint
    hint = tk.Label(report_win, text="Tip: Select a row to view daily details below.",
                    bg="white", anchor="w", fg="#6c757d", font=(FONT_SUB, 10))
    hint.pack(fill="x", padx=12, pady=(4, 10))

    tree.bind("<<TreeviewSelect>>", show_user_details)

def show_monthly_summary(month):
    global current_month, item_buttons
    current_month = month
    for row in tree.get_children():
        tree.delete(row)
    clear_item_buttons()

    summary = fetch_attendance_summary(month)
    for username, name, first_attendance, last_attendance, hr_salary in summary:
        total_hours = calculate_hours(first_attendance, last_attendance)
        total_hours_int = int(total_hours)
        monthly_pay = hr_salary * total_hours_int if total_hours_int >= 1 else 0.0

        item_id = tree.insert("", "end",
                              values=(username, name, f"{total_hours_int} hrs", f"Rs. {monthly_pay:.2f}", ""))

        # Create a nicely styled "Print" button with better spacing (handled in reposition_buttons)
        btn = ttk.Button(report_win, text="Print", bootstyle="success",
                         command=lambda emp_name=name, uname=username, th=total_hours_int, mp=monthly_pay, m=month:
                         open_salary_slip(emp_name, uname, th, mp, m))
        item_buttons[item_id] = btn

    report_win.after(60, reposition_buttons)

def show_user_details(event):
    selected_item = tree.selection()
    if selected_item:
        username = tree.item(selected_item[0], 'values')[0]
        for row in tree_details.get_children():
            tree_details.delete(row)
        details = fetch_user_details(username)
        for date, fatime, latime in details:
            tree_details.insert("", "end", values=(date, fatime, latime))

# ---------- UI Helpers ----------
def load_icon(file, size=(64, 64)):
    try:
        img = Image.open(file)
        img = img.resize(size, Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(img)
    except:
        im = Image.new("RGBA", size, (220, 230, 240, 255))
        return ImageTk.PhotoImage(im)

def create_card(parent, icon, title, subtitle, command, bg="#ffffff"):
    card = tk.Frame(parent, bg=bg, highlightthickness=0, bd=0)
    container = tk.Frame(card, bg=bg, padx=18, pady=18, highlightthickness=1)
    container.config(highlightbackground="#e5e7eb")
    container.pack(fill="both", expand=True)

    # Hover effect
    def on_enter(e):
        container.config(highlightbackground="#1b74c9")
    def on_leave(e):
        container.config(highlightbackground="#e5e7eb")

    container.bind("<Enter>", on_enter)
    container.bind("<Leave>", on_leave)

    icon_lbl = tk.Label(container, image=icon, bg=bg)
    icon_lbl.pack(pady=(4, 10))

    tk.Label(container, text=title, font=(FONT_HEAD, 14, "bold"), bg=bg, fg="#1b2430").pack()
    tk.Label(container, text=subtitle, font=(FONT_SUB, 10), bg=bg, fg="#6c757d").pack(pady=(2, 10))

    ttk.Button(container, text="Open", bootstyle="primary", command=command).pack(pady=(6, 0))
    return card

# ---------- Main UI ----------
style = Style("flatly")
root = style.master
root.title("Smart Attendance + HR")
root.geometry("980x620")
root.configure(bg="#ecf0f1")

# Fonts (try Poppins first)
FONT_HEAD = get_preferred_font("Poppins", "SF Pro Display")
FONT_SUB  = get_preferred_font("Poppins", "SF Pro Text")
FONT_BODY = get_preferred_font("Poppins", "Segoe UI")
FONT_BUTTON = FONT_BODY

# Top hero section
hero = tk.Frame(root, bg="#f6f9ff")
hero.pack(fill="x")

title = tk.Label(
    hero,
    text="Welcome to HRMS",
    font=(FONT_HEAD, 24, "bold"),
    bg="#f6f9ff",
    fg="#1b74c9"
)
title.pack(pady=(18, 0))

subtitle = tk.Label(
    hero,
    text="Control what you want",
    font=(FONT_SUB, 12),
    bg="#f6f9ff",
    fg="#5a6a85"
)
subtitle.pack(pady=(6, 18))

# Cards area (responsive grid)
cards_wrap = tk.Frame(root, bg="#ecf0f1")
cards_wrap.pack(fill="both", expand=True, padx=20, pady=20)

cards = tk.Frame(cards_wrap, bg="#ecf0f1")
cards.pack(expand=True)

register_icon = load_icon("C:/Users/MSI/Desktop/Projects/python/AiSmartAts/add.png")
report_icon   = load_icon("C:/Users/MSI/Desktop/Projects/python/AiSmartAts/report.png")

card1 = create_card(cards, register_icon, "Register Employee",
                    "Add a new employee with photo", open_registration_window, bg="#ffffff")
card2 = create_card(cards, report_icon, "Attendance Report",
                    "View monthly summary & slips", open_report_window, bg="#ffffff")

# Place cards in a responsive grid
cards.grid_columnconfigure(0, weight=1, uniform="cards")
cards.grid_columnconfigure(1, weight=1, uniform="cards")
cards.grid_rowconfigure(0, weight=1)

card1.grid(row=0, column=0, sticky="nsew", padx=16, pady=12, ipadx=6, ipady=6)
card2.grid(row=0, column=1, sticky="nsew", padx=16, pady=12, ipadx=6, ipady=6)

# Footer
footer = tk.Frame(root, bg="#ecf0f1")
footer.pack(fill="x", pady=(0, 10))
tk.Label(footer, text="© Smart Attendance + HR", bg="#ecf0f1", fg="#8a94a6", font=(FONT_SUB, 10)).pack()

root.mainloop()
