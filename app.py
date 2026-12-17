
import os
import sqlite3
import secrets
from functools import wraps
from pathlib import Path

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, abort, Response,
    send_from_directory
)
from werkzeug.utils import secure_filename

# =========================
# تنظیمات اصلی
# =========================

ROOT = Path(__file__).resolve().parent
UPLOAD = ROOT / "static" / "uploads"
UPLOAD.mkdir(parents=True, exist_ok=True)

DB = ROOT / "music.db"

# رمز مدیریت
# حتماً قبل از انتشار عمومی تغییر بده
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "Dmusic@2026#Admin"

app = Flask(
    __name__,
    template_folder=str(ROOT),
    static_folder=str(ROOT / "static"),
    static_url_path="/static"
)

app.secret_key = (
    os.environ.get("FLASK_SECRET_KEY")
    or secrets.token_hex(32)
)

app.config["MAX_CONTENT_LENGTH"] = 80 * 1024 * 1024

AUDIO_EXT = {"mp3", "wav", "ogg", "m4a", "aac", "flac"}
IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "gif"}


# =========================
# دیتابیس
# =========================

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                artist TEXT,
                genre TEXT,
                country TEXT,
                year TEXT,
                lyrics TEXT,
                audio TEXT,
                cover TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


# =========================
# امنیت مدیریت
# =========================

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return redirect(
                url_for("login", next=request.path)
            )
        return fn(*args, **kwargs)
    return wrapped


def allowed(filename, extensions):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in extensions
    )


@app.context_processor
def common():
    return {"is_admin": bool(session.get("admin"))}


# =========================
# صفحه اصلی
# =========================

@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    genre = request.args.get("genre", "").strip()
    country = request.args.get("country", "").strip()
    artist = request.args.get("artist", "").strip()
    year = request.args.get("year", "").strip()

    sql = "SELECT * FROM tracks WHERE 1=1"
    vals = []

    for field, value in (
        ("title", q),
        ("genre", genre),
        ("country", country),
        ("artist", artist),
        ("year", year)
    ):
        if value:
            sql += f" AND {field} LIKE ?"
            vals.append(f"%{value}%")

    sql += " ORDER BY id DESC"

    with db() as con:
        tracks = con.execute(sql, vals).fetchall()

        genres = [
            r[0] for r in con.execute(
                "SELECT DISTINCT genre FROM tracks "
                "WHERE genre IS NOT NULL AND genre!='' ORDER BY genre"
            )
        ]

        countries = [
            r[0] for r in con.execute(
                "SELECT DISTINCT country FROM tracks "
                "WHERE country IS NOT NULL AND country!='' ORDER BY country"
            )
        ]

    return render_template(
        "index.html",
        tracks=tracks,
        genres=genres,
        countries=countries,
        filters=request.args
    )


# =========================
# جزئیات آهنگ
# =========================

@app.route("/track/<int:track_id>")
def track(track_id):
    with db() as con:
        item = con.execute(
            "SELECT * FROM tracks WHERE id=?",
            (track_id,)
        ).fetchone()

    if not item:
        abort(404)

    return render_template("track.html", item=item)


# =========================
# دانلود متن آهنگ
# =========================

@app.route("/lyrics/<int:track_id>.txt")
def lyrics_download(track_id):
    with db() as con:
        item = con.execute(
            "SELECT title, artist, lyrics FROM tracks WHERE id=?",
            (track_id,)
        ).fetchone()

    if not item:
        abort(404)

    body = (
        f"{item['title']} - {item['artist'] or ''}\n\n"
        f"{item['lyrics'] or ''}"
    )

    return Response(
        body,
        mimetype="text/plain; charset=utf-8",
        headers={
            "Content-Disposition":
            f'attachment; filename="lyrics-{track_id}.txt"'
        }
    )


# =========================
# ورود مدیریت
# =========================

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        correct_username = secrets.compare_digest(
            username,
            ADMIN_USERNAME
        )

        correct_password = secrets.compare_digest(
            password,
            ADMIN_PASSWORD
        )

        if correct_username and correct_password:
            session.clear()
            session.permanent = True
            session["admin"] = True

            next_url = request.args.get("next", "")

            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)

            return redirect(url_for("admin"))

        flash("نام کاربری یا رمز عبور اشتباه است.", "error")

    return render_template("login.html")


# =========================
# خروج مدیریت
# =========================

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# =========================
# پنل مدیریت
# =========================

@app.route("/admin")
@admin_required
def admin():
    with db() as con:
        tracks = con.execute(
            "SELECT * FROM tracks ORDER BY id DESC"
        ).fetchall()

    return render_template("admin.html", tracks=tracks)


# =========================
# افزودن و ویرایش آهنگ
# =========================

@app.route("/admin/save", methods=["POST"])
@admin_required
def save_track():
    title = request.form.get("title", "").strip()

    if not title:
        flash("نام آهنگ الزامی است.", "error")
        return redirect(url_for("admin"))

    audio_name = None
    cover_name = None

    audio = request.files.get("audio")
    cover = request.files.get("cover")

    if audio and audio.filename:
        if not allowed(audio.filename, AUDIO_EXT):
            flash("فرمت فایل صوتی پشتیبانی نمی‌شود.", "error")
            return redirect(url_for("admin"))

        audio_name = (
            secrets.token_hex(12)
            + "_"
            + secure_filename(audio.filename)
        )

        audio.save(UPLOAD / audio_name)

    if cover and cover.filename:
        if not allowed(cover.filename, IMAGE_EXT):
            flash("فرمت تصویر پشتیبانی نمی‌شود.", "error")
            return redirect(url_for("admin"))

        cover_name = (
            secrets.token_hex(12)
            + "_"
            + secure_filename(cover.filename)
        )

        cover.save(UPLOAD / cover_name)

    track_id = request.form.get("track_id", "").strip()

    fields = (
        title,
        request.form.get("artist", "").strip(),
        request.form.get("genre", "").strip(),
        request.form.get("country", "").strip(),
        request.form.get("year", "").strip(),
        request.form.get("lyrics", "").strip()
    )

    with db() as con:
        if track_id:
            old = con.execute(
                "SELECT id FROM tracks WHERE id=?",
                (track_id,)
            ).fetchone()

            if not old:
                abort(404)

            con.execute("""
                UPDATE tracks
                SET title=?, artist=?, genre=?, country=?,
                    year=?, lyrics=?,
                    audio=COALESCE(?,audio),
                    cover=COALESCE(?,cover)
                WHERE id=?
            """, (*fields, audio_name, cover_name, track_id))

        else:
            con.execute("""
                INSERT INTO tracks
                (title,artist,genre,country,year,lyrics,audio,cover)
                VALUES (?,?,?,?,?,?,?,?)
            """, (*fields, audio_name, cover_name))

    flash("آهنگ ذخیره شد.", "success")
    return redirect(url_for("admin"))


# =========================
# حذف آهنگ
# =========================

@app.route("/admin/delete/<int:track_id>", methods=["POST"])
@admin_required
def delete_track(track_id):
    with db() as con:
        row = con.execute(
            "SELECT audio, cover FROM tracks WHERE id=?",
            (track_id,)
        ).fetchone()

        if row:
            con.execute(
                "DELETE FROM tracks WHERE id=?",
                (track_id,)
            )

            for name in (row["audio"], row["cover"]):
                if name:
                    try:
                        (UPLOAD / name).unlink(missing_ok=True)
                    except OSError:
                        pass

    flash("آهنگ حذف شد.", "success")
    return redirect(url_for("admin"))


# =========================
# ویرایش آهنگ
# =========================

@app.route("/admin/edit/<int:track_id>")
@admin_required
def edit_track(track_id):
    with db() as con:
        item = con.execute(
            "SELECT * FROM tracks WHERE id=?",
            (track_id,)
        ).fetchone()

        tracks = con.execute(
            "SELECT * FROM tracks ORDER BY id DESC"
        ).fetchall()

    if not item:
        abort(404)

    return render_template(
        "admin.html",
        tracks=tracks,
        item=item
    )


# =========================
# فایل‌های آپلودشده
# =========================

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD, filename)


# =========================
# شروع برنامه
# =========================

init_db()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
