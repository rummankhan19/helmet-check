"""Helmet entry check: upload worker photos, see who may not enter the site."""

import csv
import io
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from flask import (Flask, Response, abort, redirect, render_template, request,
                   send_from_directory, url_for)
from PIL import Image, ImageDraw, ImageOps

from detector import ALLOWED, BLOCKED, CHECK, HelmetDetector

COLOURS = {ALLOWED: "#15803d", BLOCKED: "#b91c1c", CHECK: "#b45309"}
MAX_SIDE = 2000
COLUMNS = ("batch", "checked_at", "photo_taken_at", "file_name", "worker",
           "decision", "helmet_score", "reason", "image")


def explain(decision, score):
    if decision == BLOCKED:
        return ("No safety helmet detected. This worker is not allowed to enter "
                "the building: without a helmet they are not protected from "
                "falling objects or head impacts. They must put on a helmet and "
                "be checked again before going in.")
    if decision == ALLOWED:
        return "Safety helmet detected. Helmet check passed."
    if score is None:
        return ("The worker's head could not be seen clearly. Do not allow entry "
                "until a supervisor has checked them or a clearer photo is taken.")
    return ("The system is not sure this is a safety helmet. Do not allow entry "
            "until a supervisor has checked.")


def photo_time(image):
    """When the camera says the photo was taken, if it recorded that."""
    exif = image.getexif()
    value = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
    try:
        return datetime.strptime(str(value), "%Y:%m:%d %H:%M:%S").isoformat(" ")
    except ValueError:
        return None


def save_worker_image(image, result, path):
    """Save the worker's part of the photo with their head outlined."""
    x1, y1, x2, y2 = result["box"]
    pad = 0.15 * max(x2 - x1, y2 - y1)
    if result["box"] == result["head"]:
        pad *= 4
    left, top = max(0, int(x1 - pad)), max(0, int(y1 - pad))
    right, bottom = min(image.width, int(x2 + pad)), min(image.height, int(y2 + pad))
    crop = image.crop((left, top, max(right, left + 1), max(bottom, top + 1)))
    if result["head"]:
        hx1, hy1, hx2, hy2 = result["head"]
        ImageDraw.Draw(crop).rectangle(
            (hx1 - left, hy1 - top, hx2 - left, hy2 - top),
            outline=COLOURS[result["decision"]], width=max(2, crop.width // 100))
    crop.save(path, quality=88)


def create_app(detector=None, data_dir=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
    data = Path(data_dir or Path(__file__).parent / "data").resolve()
    images = data / "images"
    images.mkdir(parents=True, exist_ok=True)
    state = {"detector": detector}

    def query(sql, args=()):
        db = sqlite3.connect(data / "checks.db")
        db.row_factory = sqlite3.Row
        try:
            with db:
                return db.execute(sql, args).fetchall()
        finally:
            db.close()

    query(f"CREATE TABLE IF NOT EXISTS checks (id INTEGER PRIMARY KEY, {', '.join(COLUMNS)})")

    def record(**row):
        query(f"INSERT INTO checks ({', '.join(COLUMNS)}) "
              f"VALUES ({', '.join('?' * len(COLUMNS))})",
              [row.get(name) for name in COLUMNS])

    def check_photo(upload, batch, first):
        """Check one photo, numbering its workers from first. Returns how many it had."""
        file_name = Path(upload.filename.replace("\\", "/")).name
        now = datetime.now().isoformat(" ", "seconds")
        common = {"batch": batch, "checked_at": now, "file_name": file_name}
        try:
            original = Image.open(upload.stream)
            taken = photo_time(original)
            image = ImageOps.exif_transpose(original).convert("RGB")
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            record(**common, worker="-", decision=CHECK,
                   reason="This file could not be read as a photo. Use JPG or PNG. "
                          "iPhone HEIC photos must be converted first.")
            return 0
        image.thumbnail((MAX_SIDE, MAX_SIDE))
        common["photo_taken_at"] = taken
        results = state["detector"].check(image)
        if not results:
            name = f"{uuid.uuid4().hex}.jpg"
            image.save(images / name, quality=88)
            record(**common, worker="-", decision=CHECK, image=name,
                   reason="No worker was found in this photo. Take a clearer one.")
        for number, result in enumerate(results, first):
            name = f"{uuid.uuid4().hex}.jpg"
            save_worker_image(image, result, images / name)
            record(**common, worker=f"Worker {number}", decision=result["decision"],
                   helmet_score=result["score"], image=name,
                   reason=explain(result["decision"], result["score"]))
        return len(results)

    def page(rows, title, error=None, status=200):
        counts = {d: sum(r["decision"] == d for r in rows) for d in COLOURS}
        # Problems first, then the order in which they were uploaded.
        order = {BLOCKED: 0, CHECK: 1, ALLOWED: 2}
        rows = sorted(rows, key=lambda r: order[r["decision"]])
        return render_template("index.html", rows=rows, counts=counts,
                               title=title, error=error), status

    @app.get("/")
    def home():
        return page([], None)

    @app.post("/check")
    def check():
        uploads = [f for f in request.files.getlist("photos") if f.filename]
        if not uploads:
            return page([], None, "Choose at least one photo first.", 400)
        if state["detector"] is None:
            try:
                state["detector"] = HelmetDetector()
            except (FileNotFoundError, ImportError) as error:
                return page([], None, str(error), 503)
        batch = uuid.uuid4().hex
        workers = 0
        for upload in uploads:
            workers += check_photo(upload, batch, workers + 1)
        return redirect(url_for("show_batch", batch=batch))

    @app.get("/batch/<batch>")
    def show_batch(batch):
        rows = query("SELECT * FROM checks WHERE batch = ? ORDER BY id", (batch,))
        return page(rows, "Results") if rows else abort(404)

    @app.get("/log")
    def log():
        rows = query("SELECT * FROM checks WHERE decision != ? ORDER BY id DESC LIMIT 200",
                     (ALLOWED,))
        return page(rows, "Workers stopped or needing a check")

    @app.post("/log/clear")
    def clear_log():
        """Permanently delete the stopped and needs-a-check records and pictures."""
        # Browsers send Origin with a form post: refuse one made by another website.
        if request.headers.get("Origin") != request.host_url.rstrip("/"):
            abort(403)
        for row in query("DELETE FROM checks WHERE decision != ? RETURNING image", (ALLOWED,)):
            if row["image"]:
                (images / row["image"]).unlink(missing_ok=True)
        return redirect(url_for("log"))

    @app.get("/log.csv")
    def log_csv():
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(COLUMNS)
        for row in query("SELECT * FROM checks ORDER BY id"):
            # A leading quote stops spreadsheets running a file name as a formula.
            writer.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+@" and v
                             else v for v in (row[c] for c in COLUMNS)])
        return Response(out.getvalue(), mimetype="text/csv", headers={
            "Content-Disposition": "attachment; filename=helmet_checks.csv"})

    @app.get("/images/<name>")
    def image(name):
        return send_from_directory(images, name)

    @app.errorhandler(413)
    def too_large(_):
        return page([], None, "These photos are over 100 MB in total. Upload fewer.", 413)

    return app


if __name__ == "__main__":
    # Local machine only: the app has no login and stores photos of people.
    create_app().run(host="127.0.0.1", port=5050)
