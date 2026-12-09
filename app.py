import hmac
import os
import re
import secrets
import uuid
from datetime import date, timedelta
from io import BytesIO

from urllib.parse import urlsplit

import click
from flask import Flask, abort, jsonify, render_template, request, send_file, send_from_directory, session, g
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect, CSRFError #security
from flask_talisman import Talisman #security import
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix
from sqlalchemy.orm import selectinload
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from models import (
    db, UserDataTable, Major, Player, SportSeason, SportSeasonPlayer,
    AdminAccount, RecruitmentSubmission, ScheduleEvent, TeamStaff, SeasonRecord,
    StaffProfile, AlumniProfile, NewsArticle, SiteSetting, StoredImage
)

#security import
from dotenv import load_dotenv
load_dotenv()

SITE_DIR = os.path.dirname(os.path.abspath(__file__))
SITE_FILES = {"index.html", "main.html", "admin.html", "script.js", "admin.js", "style.css"}

# These must match the <option> values in the join form in index.html.
POSITION_CHOICES = {
    "Loosehead Prop (1)", "Hooker (2)", "Tighthead Prop (3)", "Lock (4)", "Lock (5)",
    "Blindside Flanker (6)", "Openside Flanker (7)", "Number 8 (8)",
    "Scrum-half (9)", "Fly-half (10)", "Left Wing (11)", "Inside Centre (12)",
    "Outside Centre (13)", "Right Wing (14)", "Full-back (15)", "Not Sure Yet"
}
EXPERIENCE_CHOICES = {"None", "Beginner", "Intermediate", "Advanced"}

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MIN_ADMIN_PASSWORD_LENGTH = 10

# Routes under /api/ that do not require the X-API-Key header.
PUBLIC_API_PATHS = {
    "/api/recruitment",
    "/api/events",
    "/api/staff",
    "/api/season-records",
    "/api/staff-profiles",
    "/api/alumni",
    "/api/news",
    "/api/site-settings",
}
SESSION_API_PREFIX = "/api/admin/"

EVENT_TYPE_CHOICES = {"game", "practice"}
HOME_AWAY_CHOICES = {"home", "away"}
EVENT_STATUS_CHOICES = {"scheduled", "cancelled", "postponed"}
STAFF_CONFIG_ID = "main"
SEASON_LABEL_PATTERN = re.compile(r"^\d{4}-\d{4}$")
STAFF_UPLOAD_DIR = os.path.abspath(os.getenv(
    "STAFF_UPLOAD_DIR",
    os.path.join(SITE_DIR, "uploads", "staff")
))
STAFF_IMAGE_SIZE = (200, 200)
STAFF_IMAGE_FIELDS = {
    "president": "PresidentImage",
    "coach": "CoachImage",
    "captain": "CaptainImage"
}
ALLOWED_STAFF_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000,"
    "http://127.0.0.1:3000,"
    "http://localhost:5173,"
    "http://127.0.0.1:5173"
)

csrf = CSRFProtect() #security

def csv_env(name, default):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def persist_image_bytes(image_bytes, mime_type, prefix):
    """Store an uploaded image in the relational database."""
    image_id = f"{prefix}-{uuid.uuid4().hex}"
    db.session.add(StoredImage(
        ImageID=image_id,
        MimeType=mime_type,
        ImageData=image_bytes,
    ))
    db.session.flush()
    return f"/api/images/{image_id}"


def remove_persisted_image(image_url):
    """Delete a DB-backed image, or clean up a legacy local upload."""
    if not isinstance(image_url, str):
        return

    if image_url.startswith("/api/images/"):
        image_id = image_url.rsplit("/", 1)[-1]
        image = db.session.get(StoredImage, image_id)
        if image is not None:
            db.session.delete(image)
            db.session.commit()
        return

    if image_url.startswith("/uploads/staff/"):
        filename = secure_filename(image_url.rsplit("/", 1)[-1])
        if not filename:
            return
        filepath = os.path.realpath(os.path.join(STAFF_UPLOAD_DIR, filename))
        upload_root = os.path.realpath(STAFF_UPLOAD_DIR)
        if os.path.commonpath([filepath, upload_root]) == upload_root and os.path.isfile(filepath):
            try:
                os.remove(filepath)
            except OSError:
                pass

def column_max_length(model, column_name):
    column = model.__table__.columns.get(column_name)
    return getattr(getattr(column, "type", None), "length", None)
from urllib.parse import urlsplit
import ipaddress
import re


def validate_url(value, field_name="URL", required=False, allowed_domains=None):
    if value in (None, ""):
        if required:
            return None, f"{field_name} is required"
        return None, None

    if not isinstance(value, str):
        return None, f"{field_name} must be a valid URL"

    value = value.strip()

    if len(value) > 500:
        return None, f"{field_name} must not exceed 500 characters"

    if any(ord(char) < 32 or char.isspace() for char in value):
        return None, f"{field_name} contains invalid characters"

    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname

        if (
            parsed.scheme.lower() != "https"
            or not hostname
            or not parsed.netloc
            or parsed.username
            or parsed.password
        ):
            return None, f"{field_name} must be a valid HTTPS URL"

        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return None, f"{field_name} has an invalid port"

        try:
            ipaddress.ip_address(hostname)
            return None, f"{field_name} cannot use an IP address"
        except ValueError:
            pass

        if not re.fullmatch(r"[A-Za-z0-9.-]+", hostname):
            return None, f"{field_name} has an invalid hostname"

        if allowed_domains:
            hostname = hostname.lower().rstrip(".")
            if not any(
                hostname == domain or hostname.endswith("." + domain)
                for domain in allowed_domains
            ):
                return None, f"{field_name} uses an unsupported domain"

    except ValueError:
        return None, f"{field_name} is not a valid URL"

    return value, None

# This validates a string, making sure that it is a valid string within the required length and having necessary data.
def validate_string(value, field_name, required=False, max_length=None):
    if value is None:
        return (None, f"Missing {field_name} field") if required else (None, None)

    if not isinstance(value, str):
        return None, f"{field_name} is not a String"

    value = value.strip()

    if not value:
        return (None, f"Missing {field_name}") if required else (None, None)

    if max_length is not None and len(value) > max_length:
        return None, f"{field_name} must be less than {max_length} characters in length"
    return value, None

# This parses the date from a String
def parse_date(value):
    if value is None or value == "":
        return None

    if not isinstance(value, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        return None

    try:
        return date.fromisoformat(value)

    except ValueError:
        return None

def request_object():
    data = request.get_json(silent=True)

    if isinstance(data, dict):
        return data, None

    return None, (jsonify({"error": "No request body was found"}), 400)

def pagination_values():
    try:
        page = int(request.args.get("page", "1"))
        per_page = int(request.args.get("per_page", "25"))
    except (TypeError, ValueError):
        return None, None, (jsonify({"error": "page and per_page must be integers"}), 400)

    if page < 1 or per_page < 1:
        return None, None, (jsonify({"error": "page and per_page must be positive integers"}), 400)
    return page, min(per_page, 100), None

def paginated_response(key, pagination, serializer):
    return jsonify({
        key: [serializer(item) for item in pagination.items],
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages
    })

def player_error(message):
    return jsonify({"error": message}), 400

# This validates the data for each player.
def validate_player_data(data):
    first_name, error = validate_string(
        data.get("FirstName"), "FirstName", True, column_max_length(Player, "FirstName")
    )
    if error:
        return None, error

    last_name, error = validate_string(
        data.get("LastName"), "LastName", True, column_max_length(Player, "LastName")
    )
    if error:
        return None, error

    major_id, error = validate_major_id(data.get("MajorID"))
    if error:
        return None, error

    stockton_id, error = validate_stockton_id(data.get("StocktonID"))
    if error:
        return None, error

    date_of_birth, error = validate_player_date(data.get("DateOfBirth"), "DateOfBirth")
    if error:
        return None, error

    graduation_date, error = validate_player_date(
        data.get("GraduationDateExpected"), "GraduationDateExpected"
    )
    if error:
        return None, error

    if date_of_birth and graduation_date and graduation_date <= date_of_birth:
        return None, "Graduation Date must be after the Date of Birth"

    return {
        "MajorID": major_id,
        "StocktonID": stockton_id,
        "FirstName": first_name,
        "LastName": last_name,
        "DateOfBirth": date_of_birth,
        "GraduationDateExpected": graduation_date
    }, None


def validate_major_id(value):
    if value is None or value == "":
        return None, None
    if not isinstance(value, str) or not value.strip():
        return None, "MajorID is a invalid string"

    major_id = value.strip()
    if db.session.get(Major, major_id) is None:
        return None, "Major not found"
    return major_id, None


def validate_stockton_id(value):
    if value is None:
        return None, None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None, "StocktonID must be a integer or string"

    stockton_id = str(value).strip()
    if not stockton_id:
        return None, None

    max_length = column_max_length(Player, "StocktonID")
    if max_length is not None and len(stockton_id) > max_length:
        return None, f"StocktonID must be equal to or less than {max_length} characters"
    return stockton_id, None

def validate_player_date(value, field_name):
    parsed_date = parse_date(value)
    if value not in (None, "") and parsed_date is None:
        return None, f"{field_name} is not a valid date or is not in YYYY-MM-DD format."
    return parsed_date, None

def player_to_dict(player):
    major = player.major
    return {
        "PlayerID": player.PlayerID,
        "MajorID": player.MajorID,
        "major": {
            "MajorUUID": major.MajorUUID,
            "MajorName": major.MajorName
        }

        if major else None,
        "StocktonID": player.StocktonID,
        "FirstName": player.FirstName,
        "LastName": player.LastName,
        "DateOfBirth": player.DateOfBirth.isoformat() if player.DateOfBirth else None,
        "GraduationDateExpected": player.GraduationDateExpected.isoformat()
        if player.GraduationDateExpected else None
    }

def major_to_dict(major):
    return {"MajorUUID": major.MajorUUID, "MajorName": major.MajorName}

def season_to_dict(season):
    return {
        "SportUUID": season.SportUUID,
        "SportName": season.SportName,
        "StartDate": season.StartDate.isoformat() if season.StartDate else None,
        "EndDate": season.EndDate.isoformat() if season.EndDate else None
    }


def configure_app(app):
    default_sqlite_path = os.path.join(
        SITE_DIR, "instance", "school.db"
    ).replace("\\", "/")

    database_url = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{default_sqlite_path}"
    )

    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://",
            "postgresql+psycopg2://",
            1
        )
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://",
            "postgresql+psycopg2://",
            1
        )
    elif database_url.startswith("postgresql+psycopg://"):
        database_url = database_url.replace(
            "postgresql+psycopg://",
            "postgresql+psycopg2://",
            1
        )

    if database_url.startswith("sqlite:///"):
        sqlite_path = database_url.replace(
            "sqlite:///", "", 1
        )
        sqlite_dir = os.path.dirname(sqlite_path)

        if sqlite_dir:
            os.makedirs(sqlite_dir, exist_ok=True)

    using_sqlite = database_url.startswith("sqlite:")

    secret_key = os.getenv("SECRET_KEY")

    is_production = (
        os.getenv("FLASK_ENV", "").lower() == "production"
        or os.getenv("RENDER", "") == "true"
    )

    if not secret_key:
        if is_production or not using_sqlite:
            raise ValueError(
                "SECRET_KEY environment variable is required."
            )

        secret_key = "dev-local-secret"

    secure_cookies = (
        os.getenv(
            "SESSION_COOKIE_SECURE",
            "true" if is_production else "false"
        ).strip().lower() in {"1", "true", "yes"}
    )

    engine_options = {}
    if not using_sqlite:
        engine_options = {
            "pool_pre_ping": True,
            "pool_recycle": 300,
            "pool_timeout": 30,
        }

    app.config.update(
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_ENGINE_OPTIONS=engine_options,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        API_KEY=os.getenv("API_KEY"),
        SECRET_KEY=secret_key,
        MAX_CONTENT_LENGTH=12 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=secure_cookies,
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30) #changed from hours to minutes, not a good idea to leave a session open for that long.
    )


def configure_extensions(app):
    db.init_app(app)
    csrf.init_app(app)

    secure_cookies = app.config["SESSION_COOKIE_SECURE"]

    Talisman(
        app,
        content_security_policy={
            "default-src": ["'self'"],
            "script-src": [
                "'self'",
                "https://cdn.jsdelivr.net"
            ],
            "style-src": [
                "'self'",
                "'unsafe-inline'",
                "https://cdn.jsdelivr.net"
            ],
            "img-src": [
                "'self'",
                "data:",
                "https://images.unsplash.com",
                "https://*.unsplash.com",
                "https:"
            ],
            "font-src": [
                "'self'",
                "https://cdn.jsdelivr.net"
            ]
        },
        force_https=secure_cookies
    )

    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": csv_env(
                    "CORS_ORIGINS",
                    DEFAULT_CORS_ORIGINS
                )
            }
        },
        allow_headers=[
            "Content-Type",
            "X-API-Key",
            "X-CSRF-Token"
        ],
        methods=[
            "GET",
            "POST",
            "PUT",
            "DELETE",
            "OPTIONS"
        ],
        supports_credentials=False
    )

    return Limiter(
        key_func=get_remote_address,
        app=app,
        default_limits=["200 per minute"],
        storage_uri=os.getenv(
            "RATELIMIT_STORAGE_URI",
            "memory://"
        )
    )


# This is the security for the login registration

#everytime admin clicks on something, the 300minute timer resets.
def register_security(app):
    @app.before_request
    def refresh_session_timer():
        if request.path.startswith("/api/admin/") and "admin_id" in session:
            session.permanent = True
            session.modified = True

    @app.before_request
    def require_api_key():
        if not request.path.startswith("/api/") or request.method == "OPTIONS":
            return None

        if (
            request.path in PUBLIC_API_PATHS
            or request.path.startswith("/api/images/")
            or request.path.startswith(SESSION_API_PREFIX)
        ):
            return None

        configured_key = app.config.get("API_KEY")
        # This checks to make sure the API key is valid
        if not configured_key:
            return jsonify({"error": "The API has no or a incorrect configration"}), 503

        if not hmac.compare_digest(request.headers.get("X-API-Key", ""), configured_key):
            return jsonify({"error": "Unauthorized"}), 401
        return None

# This creates the error handlers for the API.
def register_error_handlers(app):
    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "The resource not found"}), 404

    @app.errorhandler(413)
    def upload_too_large(_error):
        return jsonify({"error": "The upload is too large. Images must be smaller than 12 MB."}), 413

    # If the rate limit is exceeded, this is thrown.
    @app.errorhandler(429)
    def rate_limit_exceeded(_error):
        return jsonify({
            "error": "The rate limit was exceeded",
            "message": "There were too many requests."
        }), 429

    @app.errorhandler(IntegrityError)
    def integrity_error(_error):
        db.session.rollback()
        return jsonify({"error": "The database data does not match the request."}), 409

    @app.errorhandler(SQLAlchemyError)
    def database_error(_error):
        db.session.rollback()
        app.logger.exception("Database operation failed")
        return jsonify({"error": "The database operation failed"}), 500

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return jsonify({"error": "Internal server error"}), 500

def register_health_route(app, limiter):
    @app.route("/health", methods=["GET"])
    @limiter.limit("30 per minute", override_defaults=False)
    def health():
        return jsonify({"name": "Student/Sports API", "version": "1.0", "status": "online"})

def register_site_routes(app):
    @app.route("/", methods=["GET"])
    def home_page():
        response = app.make_response(render_template("index.html"))
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    @app.route("/admin", methods=["GET"])
    def admin_page():
        response = app.make_response(render_template("admin.html"))
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    @app.get("/api/images/<string:image_id>")
    def stored_image_file(image_id):
        image = db.session.get(StoredImage, image_id)
        if image is None:
            abort(404)
        return send_file(
            BytesIO(image.ImageData),
            mimetype=image.MimeType,
            max_age=31536000,
            conditional=True,
        )

    @app.route("/uploads/staff/<path:filename>", methods=["GET"])
    def staff_upload_file(filename):
        # Keep existing on-disk image URLs working while old content is migrated.
        return send_from_directory(STAFF_UPLOAD_DIR, filename)

    @app.route("/images/<path:filename>", methods=["GET"])
    def site_image_file(filename):
        return send_from_directory(os.path.join(SITE_DIR, "images"), filename)

    @app.route("/<string:filename>", methods=["GET"])
    def site_file(filename):
        if filename not in SITE_FILES:
            return jsonify({"error": "The resource not found"}), 404
        response = app.make_response(send_from_directory(SITE_DIR, filename))
        if filename in {"admin.js", "style.css", "script.js"}:
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    #added error handler for csrf
    @app.errorhandler(CSRFError)
    def handle_csrf_error(e):
        return jsonify({"error": "CSRF token missing or invalid. Please refresh the page."}), 400

def validate_choice(value, field_name, choices):
    value, error = validate_string(value, field_name, required=True)
    if error:
        return None, error
    if value not in choices:
        return None, f"{field_name} is not a valid option"
    return value, None

def validate_email(value, field_name="Email"):
    email, error = validate_string(
        value, field_name, True, column_max_length(RecruitmentSubmission, "Email")
    )
    if error:
        return None, error
    if EMAIL_PATTERN.fullmatch(email) is None:
        return None, f"{field_name} is not a valid email address"
    return email.lower(), None

def validate_recruitment_data(data):
    full_name, error = validate_string(
        data.get("FullName"), "FullName", True, column_max_length(RecruitmentSubmission, "FullName")
    )
    if error:
        return None, error

    email, error = validate_email(data.get("Email"))
    if error:
        return None, error

    position, error = validate_choice(data.get("Position"), "Position", POSITION_CHOICES)
    if error:
        return None, error

    experience, error = validate_choice(
        data.get("ExperienceLevel"), "ExperienceLevel", EXPERIENCE_CHOICES
    )
    if error:
        return None, error

    comments, error = validate_string(
        data.get("Comments"), "Comments", False, column_max_length(RecruitmentSubmission, "Comments")
    )
    if error:
        return None, error

    return {
        "FullName": full_name,
        "Email": email,
        "Position": position,
        "ExperienceLevel": experience,
        "Comments": comments
    }, None

def submission_to_dict(submission):
    return {
        "SubmissionID": submission.SubmissionID,
        "FullName": submission.FullName,
        "Email": submission.Email,
        "Position": submission.Position,
        "ExperienceLevel": submission.ExperienceLevel,
        "Comments": submission.Comments,
        "SubmittedAt": submission.SubmittedAt.isoformat() if submission.SubmittedAt else None
    }

def current_admin():
    admin_id = session.get("admin_id")
    if not admin_id:
        return None

    admin = db.session.execute(
        select(AdminAccount.AdminID, AdminAccount.Email).where(
            AdminAccount.AdminID == admin_id
        )
    ).one_or_none()

    if admin is None:
        session.clear()

    return admin

def register_recruitment_routes(app, limiter):
    @app.route("/api/recruitment", methods=["POST"])
    @limiter.limit("5 per minute; 30 per day", override_defaults=False)
    def create_recruitment_submission():
        data, error = request_object()
        if error:
            return error

        submission_data, validation_error = validate_recruitment_data(data)
        if validation_error:
            return jsonify({"error": validation_error}), 400

        submission = RecruitmentSubmission(SubmissionID=str(uuid.uuid4()), **submission_data)
        db.session.add(submission)
        db.session.commit()
        return jsonify({"message": "Submission received"}), 201

def register_admin_routes(app, limiter):
    # Compared against when the email is unknown so login timing doesn't reveal which emails exist.
    dummy_password_hash = generate_password_hash(secrets.token_hex(16))

    @app.route("/api/admin/login", methods=["POST"])
    @limiter.limit("5 per minute", override_defaults=False)
    def admin_login():
        data, error = request_object()
        if error:
            return error

        email = data.get("Email")
        password = data.get("Password")
        if not isinstance(email, str) or not isinstance(password, str) or not email or not password:
            return jsonify({"error": "Email and Password are required"}), 400

        admin = db.session.execute(
            select(
                AdminAccount.AdminID,
                AdminAccount.Email,
                AdminAccount.PasswordHash,
            ).where(AdminAccount.Email == email.strip().lower())
        ).one_or_none()

        password_hash = admin.PasswordHash if admin else dummy_password_hash
        try:
            password_valid = check_password_hash(password_hash, password)
        except (TypeError, ValueError):
            app.logger.warning("An admin account has an invalid stored password hash")
            password_valid = False

        if admin is None or not password_valid:
            return jsonify({"error": "Invalid email or password"}), 401

        session.clear()
        session.permanent = True
        session["admin_id"] = admin.AdminID
        return jsonify({"Email": admin.Email})

    @app.route("/api/admin/logout", methods=["POST"])
    def admin_logout():
        session.clear()
        return jsonify({"message": "Logged out"})

    @app.route("/api/admin/me", methods=["GET"])
    def admin_me():
        admin = current_admin()
        if admin is None:
            return jsonify({"error": "Unauthorized"}), 401
        return jsonify({"Email": admin.Email})

    @app.route("/api/admin/recruitment", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def admin_list_recruitment():
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401

        page, per_page, error = pagination_values()
        if error:
            return error
        pagination = db.paginate(
            select(RecruitmentSubmission).order_by(
                RecruitmentSubmission.SubmittedAt.desc(), RecruitmentSubmission.SubmissionID
            ),
            page=page,
            per_page=per_page,
            error_out=False
        )
        return paginated_response("submissions", pagination, submission_to_dict)

    @app.route("/api/admin/recruitment/<string:submission_id>", methods=["DELETE"])
    @limiter.limit("30 per minute", override_defaults=False)
    def admin_delete_recruitment(submission_id):
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401

        #prevent fake IDS from hitting database
        try:
            uuid.UUID(submission_id)
        except ValueError:
            return jsonify({"error": "Invalid ID format"}), 400

        submission = db.session.get(RecruitmentSubmission, submission_id)
        if submission is None:
            return jsonify({"error": "Submission was not found"}), 404
        db.session.delete(submission)
        db.session.commit()
        return jsonify({"message": "Submission deleted"})

    @app.route("/api/admin/events", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def admin_list_events():
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        events = db.session.scalars(
            select(ScheduleEvent).order_by(ScheduleEvent.EventDate, ScheduleEvent.EventTime, ScheduleEvent.EventID)
        ).all()
        return jsonify({"events": [event_to_dict(event) for event in events]})

    @app.route("/api/admin/events", methods=["POST"])
    @limiter.limit("30 per minute", override_defaults=False)
    def admin_create_event():
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        data, error = request_object()
        if error:
            return error
        event_data, validation_error = validate_event_data(data)
        if validation_error:
            return jsonify({"error": validation_error}), 400
        event = ScheduleEvent(EventID=str(uuid.uuid4()), **event_data)
        db.session.add(event)
        db.session.commit()
        return jsonify(event_to_dict(event)), 201

    @app.route("/api/admin/events/<string:event_id>", methods=["PUT"])
    @limiter.limit("30 per minute", override_defaults=False)
    def admin_update_event(event_id):
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        event = db.session.get(ScheduleEvent, event_id)
        if event is None:
            return jsonify({"error": "Event was not found"}), 404
        data, error = request_object()
        if error:
            return error
        event_data, validation_error = validate_event_data(data)
        if validation_error:
            return jsonify({"error": validation_error}), 400
        for key, value in event_data.items():
            setattr(event, key, value)
        db.session.commit()
        return jsonify(event_to_dict(event))

    @app.route("/api/admin/events/<string:event_id>", methods=["DELETE"])
    @limiter.limit("30 per minute", override_defaults=False)
    def admin_delete_event(event_id):
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        #prevent fake IDS from hitting database
        try:
            uuid.UUID(event_id)
        except ValueError:
            return jsonify({"error": "Invalid ID format"}), 400

        event = db.session.get(ScheduleEvent, event_id)
        if event is None:
            return jsonify({"error": "Event was not found"}), 404
        db.session.delete(event)
        db.session.commit()
        return jsonify({"message": "Event deleted"})

    @app.route("/api/admin/staff", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def admin_get_staff():
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        return jsonify(staff_to_dict(get_or_create_staff()))

    @app.route("/api/admin/staff", methods=["PUT"])
    @limiter.limit("20 per minute", override_defaults=False)
    def admin_update_staff():
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        data, error = request_object()
        if error:
            return error
        staff_data, validation_error = validate_staff_data(data)
        if validation_error:
            return jsonify({"error": validation_error}), 400
        staff = get_or_create_staff()
        for key, value in staff_data.items():
            setattr(staff, key, value)
        db.session.commit()
        return jsonify(staff_to_dict(staff))

    @app.route("/api/admin/staff/<string:role>/image", methods=["POST"])
    @limiter.limit("20 per minute", override_defaults=False)
    def admin_upload_staff_image(role):
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401

        role_key = (role or "").strip().lower()
        image_field = STAFF_IMAGE_FIELDS.get(role_key)
        if image_field is None:
            return jsonify({"error": "Staff role was not found"}), 404

        upload = request.files.get("image")
        if upload is None or not upload.filename:
            return jsonify({"error": "An image file is required"}), 400

        content_type = (upload.mimetype or "").lower()
        if content_type not in ALLOWED_STAFF_IMAGE_TYPES:
            return jsonify({"error": "Image must be a JPG, PNG, or WEBP file"}), 400

        try:
            from PIL import Image
            image = Image.open(upload.stream).convert("RGB")
            image = crop_to_square(image).resize(STAFF_IMAGE_SIZE, Image.Resampling.LANCZOS)
        except Exception:
            return jsonify({"error": "Could not read that image file"}), 400

        staff = get_or_create_staff()
        old_image = getattr(staff, image_field, None)

        image_buffer = BytesIO()
        image.save(image_buffer, format="JPEG", quality=90)
        image_url = persist_image_bytes(image_buffer.getvalue(), "image/jpeg", role_key)
        setattr(staff, image_field, image_url)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise

        remove_persisted_image(old_image)
        return jsonify({"imageUrl": image_url})

    @app.route("/api/admin/season-records", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def admin_list_season_records():
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        return jsonify({"records": list_season_records()})

    @app.route("/api/admin/season-records", methods=["POST"])
    @limiter.limit("30 per minute", override_defaults=False)
    def admin_create_season_record():
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        data, error = request_object()
        if error:
            return error
        record_data, validation_error = validate_season_record_data(data)
        if validation_error:
            return jsonify({"error": validation_error}), 400
        existing = db.session.scalar(
            select(SeasonRecord).where(SeasonRecord.SeasonLabel == record_data["SeasonLabel"])
        )
        if existing is not None:
            return jsonify({"error": "A record for that season already exists"}), 409
        record = SeasonRecord(RecordID=str(uuid.uuid4()), **record_data)
        db.session.add(record)
        db.session.commit()
        return jsonify(season_record_to_dict(record)), 201

    @app.route("/api/admin/season-records/<string:record_id>", methods=["PUT"])
    @limiter.limit("30 per minute", override_defaults=False)
    def admin_update_season_record(record_id):
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401
        record = db.session.get(SeasonRecord, record_id)
        if record is None:
            return jsonify({"error": "Season record was not found"}), 404
        data, error = request_object()
        if error:
            return error
        record_data, validation_error = validate_season_record_data(data)
        if validation_error:
            return jsonify({"error": validation_error}), 400
        duplicate = db.session.scalar(
            select(SeasonRecord).where(
                SeasonRecord.SeasonLabel == record_data["SeasonLabel"],
                SeasonRecord.RecordID != record_id
            )
        )
        if duplicate is not None:
            return jsonify({"error": "A record for that season already exists"}), 409
        for key, value in record_data.items():
            setattr(record, key, value)
        db.session.commit()
        return jsonify(season_record_to_dict(record))

    @app.route("/api/admin/season-records/<string:record_id>", methods=["DELETE"])
    @limiter.limit("30 per minute", override_defaults=False)
    def admin_delete_season_record(record_id):
        if current_admin() is None:
            return jsonify({"error": "Unauthorized"}), 401

        #prevent fake IDs from hitting database
        try:
            uuid.UUID(record_id)
        except ValueError:
            return jsonify({"error": "Invalid ID format"}), 400

        record = db.session.get(SeasonRecord, record_id)
        if record is None:
            return jsonify({"error": "Season record was not found"}), 404
        db.session.delete(record)
        db.session.commit()
        return jsonify({"message": "Season record deleted"})

def event_to_dict(event):
    return {
        "EventID": event.EventID,
        "EventType": event.EventType,
        "Opponent": event.Opponent,
        "HomeAway": event.HomeAway,
        "Status": event.Status,
        "EventDate": event.EventDate.isoformat() if event.EventDate else None,
        "EventTime": event.EventTime,
        "Location": event.Location
    }

def staff_image_url(filename):
    if not filename:
        return ""
    if isinstance(filename, str) and filename.startswith("/api/images/"):
        return filename
    return f"/uploads/staff/{secure_filename(filename)}"

def staff_to_dict(staff):
    return {
        "PresidentName": staff.PresidentName or "",
        "CoachName": staff.CoachName or "",
        "CaptainName": staff.CaptainName or "",
        "PresidentImage": staff_image_url(getattr(staff, "PresidentImage", None)),
        "CoachImage": staff_image_url(getattr(staff, "CoachImage", None)),
        "CaptainImage": staff_image_url(getattr(staff, "CaptainImage", None))
    }

def get_or_create_staff():
    staff = db.session.get(TeamStaff, STAFF_CONFIG_ID)
    if staff is None:
        staff = TeamStaff(ConfigID=STAFF_CONFIG_ID)
        db.session.add(staff)
        db.session.commit()
    return staff

def crop_to_square(image):
    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    return image.crop((left, top, left + side, top + side))

def validate_event_data(data):
    event_type, error = validate_choice(data.get("EventType"), "EventType", EVENT_TYPE_CHOICES)
    if error:
        return None, error

    status, error = validate_choice(data.get("Status"), "Status", EVENT_STATUS_CHOICES)
    if error:
        return None, error

    event_date = parse_date(data.get("EventDate"))
    if event_date is None:
        return None, "EventDate is not a valid date or is not in YYYY-MM-DD format."

    event_time, error = validate_string(
        data.get("EventTime"), "EventTime", True, column_max_length(ScheduleEvent, "EventTime")
    )
    if error:
        return None, error

    location, error = validate_string(
        data.get("Location"), "Location", False, column_max_length(ScheduleEvent, "Location")
    )
    if error:
        return None, error

    opponent, error = validate_string(
        data.get("Opponent"), "Opponent", False, column_max_length(ScheduleEvent, "Opponent")
    )
    if error:
        return None, error

    home_away = None
    if event_type == "game":
        if not opponent:
            return None, "Opponent is required for games"
        home_away, error = validate_choice(data.get("HomeAway"), "HomeAway", HOME_AWAY_CHOICES)
        if error:
            return None, error
    else:
        raw_home_away = data.get("HomeAway")
        if raw_home_away not in (None, ""):
            home_away, error = validate_choice(raw_home_away, "HomeAway", HOME_AWAY_CHOICES)
            if error:
                return None, error
        if not opponent:
            opponent = "Team Practice"

    return {
        "EventType": event_type,
        "Opponent": opponent,
        "HomeAway": home_away,
        "Status": status,
        "EventDate": event_date,
        "EventTime": event_time,
        "Location": location
    }, None

def validate_staff_data(data):
    fields = {}
    for field_name in (
        "PresidentName", "CoachName", "CaptainName"
    ):
        value, error = validate_string(
            data.get(field_name), field_name, False, column_max_length(TeamStaff, field_name)
        )
        if error:
            return None, error
        fields[field_name] = value

    return fields, None

def season_record_to_dict(record):
    return {
        "RecordID": record.RecordID,
        "SeasonLabel": record.SeasonLabel,
        "Wins": record.Wins,
        "Losses": record.Losses
    }

def current_academic_season_label(today=None):
    today = today or date.today()
    start_year = today.year if today.month >= 8 else today.year - 1
    return f"{start_year}-{start_year + 1}"

def season_sort_key(label):
    try:
        return int(label.split("-")[0])
    except (TypeError, ValueError, IndexError):
        return 0

def list_season_records():
    records = db.session.scalars(select(SeasonRecord)).all()
    return sorted(
        [season_record_to_dict(record) for record in records],
        key=lambda item: season_sort_key(item["SeasonLabel"]),
        reverse=True
    )

def season_records_summary():
    records = list_season_records()
    current_label = current_academic_season_label()
    current = next((record for record in records if record["SeasonLabel"] == current_label), None)
    total_wins = sum(record["Wins"] for record in records)
    total_losses = sum(record["Losses"] for record in records)
    return {
        "records": records,
        "currentSeason": current_label,
        "currentRecord": current or {"SeasonLabel": current_label, "Wins": 0, "Losses": 0},
        "allTime": {"Wins": total_wins, "Losses": total_losses}
    }

def validate_season_record_data(data):
    season_label, error = validate_string(
        data.get("SeasonLabel"), "SeasonLabel", True, column_max_length(SeasonRecord, "SeasonLabel")
    )
    if error:
        return None, error
    if SEASON_LABEL_PATTERN.fullmatch(season_label) is None:
        return None, "SeasonLabel must look like 2024-2025"

    start_year, end_year = season_label.split("-")
    if int(end_year) != int(start_year) + 1:
        return None, "SeasonLabel years must be consecutive (for example 2024-2025)"

    def parse_count(value, field_name):
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            return None, f"{field_name} must be a whole number"
        if isinstance(value, str):
            value = value.strip()
            if not value.isdigit():
                return None, f"{field_name} must be a whole number"
            value = int(value)
        if value < 0:
            return None, f"{field_name} cannot be negative"
        return value, None

    wins, error = parse_count(data.get("Wins"), "Wins")
    if error:
        return None, error
    losses, error = parse_count(data.get("Losses"), "Losses")
    if error:
        return None, error

    return {
        "SeasonLabel": season_label,
        "Wins": wins,
        "Losses": losses
    }, None

def register_public_content_routes(app, limiter):
    @app.route("/api/events", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def list_events():
        events = db.session.scalars(
            select(ScheduleEvent).order_by(ScheduleEvent.EventDate, ScheduleEvent.EventTime, ScheduleEvent.EventID)
        ).all()
        return jsonify({"events": [event_to_dict(event) for event in events]})

    @app.route("/api/staff", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def list_staff():
        return jsonify(staff_to_dict(get_or_create_staff()))

    @app.route("/api/season-records", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def list_public_season_records():
        return jsonify(season_records_summary())

def register_site_content_routes(app, limiter):
    def admin_required():
        return current_admin() is not None

    def serialize_profile(item):
        return {
            "ProfileID": item.ProfileID,
            "Name": item.Name,
            "Role": item.Role,
            "Email": item.Email or "",
            "Position": item.Position or "",
            "ImageURL": item.ImageURL or "",
            "SortOrder": item.SortOrder,
        }

    def serialize_alumni(item):
        return {
            "AlumniID": item.AlumniID,
            "Name": item.Name,
            "GraduationYear": item.GraduationYear or "",
            "Position": item.Position or "",
            "Bio": item.Bio or "",
            "ImageURL": item.ImageURL or "",
        }

    def serialize_article(item):
        return {
            "ArticleID": item.ArticleID,
            "Title": item.Title,
            "Summary": item.Summary or "",
            "Body": item.Body or "",
            "ImageURL": item.ImageURL or "",
            "Published": item.Published,
            "CreatedAt": item.CreatedAt.isoformat() if item.CreatedAt else "",
        }

    def request_data():
        if request.mimetype == "multipart/form-data":
            return request.form.to_dict(), None
        data = request.get_json(silent=True)
        if isinstance(data, dict):
            return data, None
        return None, (jsonify({"error": "No request body was found"}), 400)

    def clean_text(data, key, limit, required=False):
        value = data.get(key, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        value = value.strip()
        if required and not value:
            raise ValueError(f"{key} is required")
        if len(value) > limit:
            raise ValueError(f"{key} must be {limit} characters or fewer")
        return value or None

    def parse_boolean(value, field_name):
        if isinstance(value, bool):
            return value
        if value is None or value == "":
            return True
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized in {"false", "0", "no", "off"}:
                return False
        raise ValueError(f"{field_name} must be true or false")

    def save_uploaded_image(upload, prefix):
        if upload is None or not upload.filename:
            return None

        if (upload.mimetype or "").lower() not in ALLOWED_STAFF_IMAGE_TYPES:
            raise ValueError("Image must be a JPG, PNG, or WEBP file")

        try:
            from PIL import Image, ImageOps

            upload.stream.seek(0)
            image = Image.open(upload.stream)
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Image must be a JPG, PNG, or WEBP file")
            if image.width > 8000 or image.height > 8000 or image.width * image.height > 40000000:
                raise ValueError("Image dimensions are too large")

            image = ImageOps.exif_transpose(image)
            image.load()
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            image_buffer = BytesIO()

            if has_alpha:
                image = image.convert("RGBA")
                image.save(image_buffer, format="PNG", optimize=True)
                mime_type = "image/png"
            else:
                image = image.convert("RGB")
                image.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
                image.save(image_buffer, format="JPEG", quality=88, optimize=True)
                mime_type = "image/jpeg"

            return persist_image_bytes(image_buffer.getvalue(), mime_type, prefix)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Could not read that image file") from exc

    def remove_uploaded_image(image_url):
        remove_persisted_image(image_url)

    @app.get("/api/staff-profiles")
    def public_staff_profiles():
        items = db.session.scalars(
            select(StaffProfile).order_by(StaffProfile.SortOrder, StaffProfile.Name)
        ).all()
        if items:
            return jsonify({"profiles": [serialize_profile(item) for item in items]})

        legacy = get_or_create_staff()
        fallback = []
        for role, label, email_field, image_field in [
            ("president", "PresidentName", "PresidentEmail", "PresidentImage"),
            ("coach", "CoachName", "CoachEmail", "CoachImage"),
            ("captain", "CaptainName", "CaptainEmail", "CaptainImage"),
        ]:
            name = getattr(legacy, label, None)
            if name:
                fallback.append({
                    "ProfileID": role,
                    "Name": name,
                    "Role": role,
                    "Email": getattr(legacy, email_field, "") or "",
                    "Position": "",
                    "ImageURL": staff_image_url(getattr(legacy, image_field, None)),
                    "SortOrder": 0,
                })
        return jsonify({"profiles": fallback})

    @app.route("/api/admin/staff-profiles", methods=["GET", "POST"])
    def admin_staff_profiles():
        if not admin_required():
            return jsonify({"error": "Unauthorized"}), 401

        if request.method == "GET":
            items = db.session.scalars(
                select(StaffProfile).order_by(
                    StaffProfile.Role, StaffProfile.SortOrder, StaffProfile.Name
                )
            ).all()
            return jsonify({"profiles": [serialize_profile(item) for item in items]})

        data, error = request_data()
        if error:
            return error

        image_url = None
        try:
            name = clean_text(data, "Name", 100, True)
            role = clean_text(data, "Role", 30, True)
            if role not in {"president", "coach", "captain", "player"}:
                raise ValueError("Role must be president, coach, captain, or player")

            email = clean_text(data, "Email", 254)
            position = clean_text(data, "Position", 100)
            sort_order = int(data.get("SortOrder") or 0)
            image_url = save_uploaded_image(request.files.get("image"), "profile")

            item = StaffProfile(
                ProfileID=str(uuid.uuid4()),
                Name=name,
                Role=role,
                Email=email,
                Position=position,
                ImageURL=image_url or "",
                SortOrder=sort_order,
            )
            db.session.add(item)
            db.session.commit()
            return jsonify(serialize_profile(item)), 201
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            remove_uploaded_image(image_url)
            return jsonify({"error": str(exc)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            remove_uploaded_image(image_url)
            raise

    @app.route("/api/admin/staff-profiles/<string:item_id>", methods=["PUT", "DELETE"])
    def admin_staff_profile_item(item_id):
        if not admin_required():
            return jsonify({"error": "Unauthorized"}), 401
        try:
            uuid.UUID(item_id)
        except ValueError:
            return jsonify({"error": "Invalid ID format"}), 400

        item = db.session.get(StaffProfile, item_id)
        if item is None:
            return jsonify({"error": "Profile not found"}), 404
        if request.method == "DELETE":
            old_image = item.ImageURL
            db.session.delete(item)
            db.session.commit()
            remove_uploaded_image(old_image)
            return jsonify({"message": "Deleted"})

        data, error = request_data()
        if error:
            return error
        new_image = None
        old_image = item.ImageURL
        try:
            item.Name = clean_text(data, "Name", 100, True)
            item.Role = clean_text(data, "Role", 30, True)
            if item.Role not in {"president", "coach", "captain", "player"}:
                raise ValueError("Invalid role")
            item.Email = clean_text(data, "Email", 254)
            item.Position = clean_text(data, "Position", 100)
            item.SortOrder = int(data.get("SortOrder") or 0)
            new_image = save_uploaded_image(request.files.get("image"), "profile")
            if new_image:
                item.ImageURL = new_image
            db.session.commit()
            if new_image:
                remove_uploaded_image(old_image)
            return jsonify(serialize_profile(item))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            remove_uploaded_image(new_image)
            return jsonify({"error": str(exc)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            remove_uploaded_image(new_image)
            raise

    @app.get("/api/alumni")
    def public_alumni():
        items = db.session.scalars(
            select(AlumniProfile).order_by(
                AlumniProfile.GraduationYear.desc(), AlumniProfile.Name
            )
        ).all()
        return jsonify({"alumni": [serialize_alumni(item) for item in items]})

    @app.route("/api/admin/alumni", methods=["GET", "POST"])
    def admin_alumni():
        if not admin_required():
            return jsonify({"error": "Unauthorized"}), 401
        if request.method == "GET":
            items = db.session.scalars(select(AlumniProfile).order_by(AlumniProfile.Name)).all()
            return jsonify({"alumni": [serialize_alumni(item) for item in items]})

        data, error = request_data()
        if error:
            return error
        image_url = None
        try:
            image_url = save_uploaded_image(request.files.get("image"), "alumni")
            item = AlumniProfile(
                AlumniID=str(uuid.uuid4()),
                Name=clean_text(data, "Name", 100, True),
                GraduationYear=clean_text(data, "GraduationYear", 10),
                Position=clean_text(data, "Position", 100),
                Bio=clean_text(data, "Bio", 1000),
                ImageURL=image_url or "",
            )
            db.session.add(item)
            db.session.commit()
            return jsonify(serialize_alumni(item)), 201
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            remove_uploaded_image(image_url)
            return jsonify({"error": str(exc)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            remove_uploaded_image(image_url)
            raise

    @app.route("/api/admin/alumni/<string:item_id>", methods=["PUT", "DELETE"])
    def admin_alumni_item(item_id):
        if not admin_required():
            return jsonify({"error": "Unauthorized"}), 401
        try:
            uuid.UUID(item_id)
        except ValueError:
            return jsonify({"error": "Invalid ID format"}), 400

        item = db.session.get(AlumniProfile, item_id)
        if item is None:
            return jsonify({"error": "Alumni profile not found"}), 404
        if request.method == "DELETE":
            old_image = item.ImageURL
            db.session.delete(item)
            db.session.commit()
            remove_uploaded_image(old_image)
            return jsonify({"message": "Deleted"})

        data, error = request_data()
        if error:
            return error
        new_image = None
        old_image = item.ImageURL
        try:
            item.Name = clean_text(data, "Name", 100, True)
            item.GraduationYear = clean_text(data, "GraduationYear", 10)
            item.Position = clean_text(data, "Position", 100)
            item.Bio = clean_text(data, "Bio", 1000)
            new_image = save_uploaded_image(request.files.get("image"), "alumni")
            if new_image:
                item.ImageURL = new_image
            db.session.commit()
            if new_image:
                remove_uploaded_image(old_image)
            return jsonify(serialize_alumni(item))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            remove_uploaded_image(new_image)
            return jsonify({"error": str(exc)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            remove_uploaded_image(new_image)
            raise

    @app.get("/api/news")
    def public_news():
        items = db.session.scalars(
            select(NewsArticle)
            .where(NewsArticle.Published.is_(True))
            .order_by(NewsArticle.CreatedAt.desc())
        ).all()
        return jsonify({"articles": [serialize_article(item) for item in items]})

    @app.route("/api/admin/news", methods=["GET", "POST"])
    def admin_news():
        if not admin_required():
            return jsonify({"error": "Unauthorized"}), 401
        if request.method == "GET":
            items = db.session.scalars(
                select(NewsArticle).order_by(NewsArticle.CreatedAt.desc())
            ).all()
            return jsonify({"articles": [serialize_article(item) for item in items]})

        data, error = request_data()
        if error:
            return error
        image_url = None
        try:
            image_url = save_uploaded_image(request.files.get("image"), "news")
            item = NewsArticle(
                ArticleID=str(uuid.uuid4()),
                Title=clean_text(data, "Title", 160, True),
                Summary=clean_text(data, "Summary", 500),
                Body=clean_text(data, "Body", 10000),
                ImageURL=image_url or "",
                Published=parse_boolean(data.get("Published", True), "Published"),
            )
            db.session.add(item)
            db.session.commit()
            return jsonify(serialize_article(item)), 201
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            remove_uploaded_image(image_url)
            return jsonify({"error": str(exc)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            remove_uploaded_image(image_url)
            raise

    @app.route("/api/admin/news/<string:item_id>", methods=["PUT", "DELETE"])
    def admin_news_item(item_id):
        if not admin_required():
            return jsonify({"error": "Unauthorized"}), 401
        try:
            uuid.UUID(item_id)
        except ValueError:
            return jsonify({"error": "Invalid ID format"}), 400

        item = db.session.get(NewsArticle, item_id)
        if item is None:
            return jsonify({"error": "Article not found"}), 404
        if request.method == "DELETE":
            old_image = item.ImageURL
            db.session.delete(item)
            db.session.commit()
            remove_uploaded_image(old_image)
            return jsonify({"message": "Deleted"})

        data, error = request_data()
        if error:
            return error
        new_image = None
        old_image = item.ImageURL
        try:
            item.Title = clean_text(data, "Title", 160, True)
            item.Summary = clean_text(data, "Summary", 500)
            item.Body = clean_text(data, "Body", 10000)
            item.Published = parse_boolean(data.get("Published", True), "Published")
            new_image = save_uploaded_image(request.files.get("image"), "news")
            if new_image:
                item.ImageURL = new_image
            db.session.commit()
            if new_image:
                remove_uploaded_image(old_image)
            return jsonify(serialize_article(item))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            remove_uploaded_image(new_image)
            return jsonify({"error": str(exc)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            remove_uploaded_image(new_image)
            raise

    @app.route("/api/admin/site-settings", methods=["GET", "PUT"])
    def admin_site_settings():
        if not admin_required():
            return jsonify({"error": "Unauthorized"}), 401
        if request.method == "GET":
            return jsonify({
                item.SettingKey: item.SettingValue or ""
                for item in db.session.scalars(select(SiteSetting)).all()
            })

        data, error = request_data()
        if error:
            return error

        existing = {
            item.SettingKey: item.SettingValue or ""
            for item in db.session.scalars(select(SiteSetting)).all()
        }
        instagram_url, instagram_error = validate_url(
            data.get("instagram_url", ""),
            field_name="Instagram URL",
            required=False,
            allowed_domains={"instagram.com"},
        )
        if instagram_error:
            return jsonify({"error": instagram_error}), 400

        updated_values = {
            "instagram_url": instagram_url or "",
            "logo_url": existing.get("logo_url", ""),
            "hero_image_url": existing.get("hero_image_url", ""),
            "about_image_url": existing.get("about_image_url", ""),
        }
        uploaded_images = {}
        try:
            for field_name, setting_key, prefix in [
                ("logo_image", "logo_url", "logo"),
                ("hero_image", "hero_image_url", "hero"),
                ("about_image", "about_image_url", "about"),
            ]:
                image_url = save_uploaded_image(request.files.get(field_name), prefix)
                if image_url:
                    uploaded_images[setting_key] = image_url
                    updated_values[setting_key] = image_url

            for key, value in updated_values.items():
                setting = db.session.get(SiteSetting, key)
                if setting is None:
                    setting = SiteSetting(SettingKey=key)
                    db.session.add(setting)
                setting.SettingValue = value

            db.session.commit()
            for key, new_image in uploaded_images.items():
                remove_uploaded_image(existing.get(key, ""))
            return jsonify({
                item.SettingKey: item.SettingValue or ""
                for item in db.session.scalars(select(SiteSetting)).all()
            })
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            for image_url in uploaded_images.values():
                remove_uploaded_image(image_url)
            return jsonify({"error": str(exc)}), 400
        except SQLAlchemyError:
            db.session.rollback()
            for image_url in uploaded_images.values():
                remove_uploaded_image(image_url)
            raise

    @app.get("/api/site-settings")
    def public_site_settings():
        return jsonify({
            item.SettingKey: item.SettingValue or ""
            for item in db.session.scalars(select(SiteSetting)).all()
        })

def register_user_routes(app, limiter):
    @app.route("/api/users", methods=["GET"])
    @limiter.limit("30 per minute", override_defaults=False)
    def get_users():
        page, per_page, error = pagination_values()
        if error:
            return error
        pagination = db.paginate(
            select(UserDataTable).order_by(UserDataTable.username),
            page=page,
            per_page=per_page,
            error_out=False
        )
        return paginated_response(
            "users", pagination,
            lambda user: {"UUID": user.UUID, "username": user.username}
        )

    @app.route("/api/users/<string:user_id>", methods=["GET"])
    @limiter.limit("30 per minute", override_defaults=False)
    def get_user(user_id):
        user = db.session.get(UserDataTable, user_id)
        if user is None:
            return jsonify({"error": "User was not found"}), 404
        return jsonify({"UUID": user.UUID, "username": user.username})

def register_major_routes(app, limiter):
    @app.route("/api/majors", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_majors():
        page, per_page, error = pagination_values()
        if error:
            return error
        pagination = db.paginate(
            select(Major).order_by(Major.MajorName),
            page=page,
            per_page=per_page,
            error_out=False
        )
        return paginated_response("majors", pagination, major_to_dict)

    @app.route("/api/majors/<string:major_id>", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_major(major_id):
        major = db.session.get(Major, major_id)
        if major is None:
            return jsonify({"error": "Major was not found"}), 404
        return jsonify(major_to_dict(major))

    @app.route("/api/majors", methods=["POST"])
    @limiter.limit("10 per minute", override_defaults=False)
    def create_major():
        data, error = request_object()
        if error:
            return error

        major_name, validation_error = validate_string(
            data.get("MajorName"),
            "MajorName",
            required=True,
            max_length=column_max_length(Major, "MajorName")
        )
        if validation_error:
            return jsonify({"error": validation_error}), 400

        major = Major(MajorUUID=str(uuid.uuid4()), MajorName=major_name)
        db.session.add(major)
        db.session.commit()
        return jsonify(major_to_dict(major)), 201


def register_player_routes(app, limiter):
    @app.route("/api/players", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_players():
        page, per_page, error = pagination_values()
        if error:
            return error
        statement = select(Player).options(
            selectinload(Player.major)
        ).order_by(Player.LastName, Player.FirstName, Player.PlayerID)
        pagination = db.paginate(
            statement, page=page, per_page=per_page, error_out=False
        )
        return paginated_response("players", pagination, player_to_dict)

    @app.route("/api/players/<string:player_id>", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_player(player_id):
        player = db.session.scalar(
            select(Player)
            .options(selectinload(Player.major))
            .where(Player.PlayerID == player_id)
        )
        if player is None:
            return jsonify({"error": "Player was not found"}), 404
        return jsonify(player_to_dict(player))

    @app.route("/api/players", methods=["POST"])
    @limiter.limit("10 per minute", override_defaults=False)
    def create_player():
        data, error = request_object()
        if error:
            return error

        player_data, validation_error = validate_player_data(data)
        if validation_error:
            return player_error(validation_error)

        player = Player(PlayerID=str(uuid.uuid4()), **player_data)
        db.session.add(player)
        db.session.commit()
        db.session.refresh(player)
        return jsonify(player_to_dict(player)), 201

    @app.route("/api/players/<string:player_id>/seasons", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_player_seasons(player_id):
        player = db.session.scalar(
            select(Player)
            .options(selectinload(Player.major))
            .where(Player.PlayerID == player_id)
        )
        if player is None:
            return jsonify({"error": "Player was not found"}), 404

        page, per_page, error = pagination_values()
        if error:
            return error

        statement = select(SportSeasonPlayer).options(
            selectinload(SportSeasonPlayer.sport)
        ).where(
            SportSeasonPlayer.PlayerID == player_id
        ).order_by(SportSeasonPlayer.SportUUID)
        pagination = db.paginate(
            statement, page=page, per_page=per_page, error_out=False
        )
        seasons = [
            season_to_dict(record.sport)
            for record in pagination.items
            if record.sport is not None
        ]
        return jsonify({
            "player": player_to_dict(player),
            "seasons": seasons,
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "pages": pagination.pages
        })


def register_season_routes(app, limiter):
    @app.route("/api/seasons", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_seasons():
        page, per_page, error = pagination_values()
        if error:
            return error
        pagination = db.paginate(
            select(SportSeason).order_by(SportSeason.SportName, SportSeason.SportUUID),
            page=page,
            per_page=per_page,
            error_out=False
        )

        return paginated_response("seasons", pagination, season_to_dict)

    @app.route("/api/seasons/<string:season_id>", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_season(season_id):
        season = db.session.get(SportSeason, season_id)
        if season is None:
            return jsonify({"error": "Sport season was not found"}), 404
        return jsonify(season_to_dict(season))

    @app.route("/api/seasons/<string:season_id>/players", methods=["GET"])
    @limiter.limit("60 per minute", override_defaults=False)
    def get_season_players(season_id):
        season = db.session.get(SportSeason, season_id)
        if season is None:
            return jsonify({"error": "Sport season was not found"}), 404

        page, per_page, error = pagination_values()
        if error:
            return error

        statement = (select(SportSeasonPlayer).options(selectinload(SportSeasonPlayer.player).selectinload(Player.major))
                     .where(SportSeasonPlayer.SportUUID == season_id).order_by(SportSeasonPlayer.PlayerID))
        pagination = db.paginate(
            statement, page=page, per_page=per_page, error_out=False
        )

        players = [
            player_to_dict(record.player)
            for record in pagination.items
            if record.player is not None
        ]

        return jsonify({
            "season": season_to_dict(season),
            "players": players,
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "pages": pagination.pages
        })

# This creates the Command Line Interface commands.
def register_cli_commands(app):
    @app.cli.command("init-db")
    def init_db():
        db.create_all()
        os.makedirs(STAFF_UPLOAD_DIR, exist_ok=True)
        print("Database initialized.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.password_option()
    def create_admin(email, password):
        email, error = validate_email(email)
        if error:
            raise click.BadParameter(error, param_hint="--email")
        if len(password) < MIN_ADMIN_PASSWORD_LENGTH:
            raise click.BadParameter(
                f"Password must be at least {MIN_ADMIN_PASSWORD_LENGTH} characters", param_hint="--password"
            )

        db.create_all()
        admin = db.session.scalar(select(AdminAccount).where(AdminAccount.Email == email))
        if admin is None:
            db.session.add(AdminAccount(
                AdminID=str(uuid.uuid4()), Email=email, PasswordHash=generate_password_hash(password)
            ))
            print(f"Admin account created for {email}.")
        else:
            admin.PasswordHash = generate_password_hash(password)
            print(f"Password updated for {email}.")
        db.session.commit()

    @app.cli.command("delete-admin")
    @click.option("--email", prompt=True)
    def delete_admin(email):
        admin = db.session.scalar(
            select(AdminAccount).where(AdminAccount.Email == email.strip().lower())
        )
        if admin is None:
            print(f"No admin account found for {email}.")
            return
        db.session.delete(admin)
        db.session.commit()
        print(f"Admin account {admin.Email} deleted.")

def ensure_default_admin():
    email = os.getenv("DEFAULT_ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("DEFAULT_ADMIN_PASSWORD", "")

    if not email or not password:
        return

    admin = db.session.scalar(
        select(AdminAccount).where(AdminAccount.Email == email)
    )

    if admin is None:
        admin = AdminAccount(
            AdminID=str(uuid.uuid4()),
            Email=email,
            PasswordHash=generate_password_hash(password)
        )
        db.session.add(admin)
    else:
        admin.PasswordHash = generate_password_hash(password)

    db.session.commit()

def ensure_database_ready(app):
    database_url = str(
        app.config.get("SQLALCHEMY_DATABASE_URI", "")
    )

    using_sqlite = database_url.startswith("sqlite:")

    flag = os.getenv(
        "CREATE_TABLES_ON_STARTUP",
        "auto"
    ).strip().lower()

    if flag in {"0", "false", "no"}:
        return

    if not using_sqlite and flag not in {"1", "true", "yes"}:
        return

    with app.app_context():
        db.create_all()

        os.makedirs(STAFF_UPLOAD_DIR, exist_ok=True)

        ensure_default_admin()

def create_app():
    app = Flask(
        __name__,
        template_folder=SITE_DIR
    )

    configure_app(app)
    os.makedirs(STAFF_UPLOAD_DIR, exist_ok=True)

    app.wsgi_app = ProxyFix(
        app.wsgi_app,
        x_for=1,
        x_proto=1,
        x_host=1
    )

    limiter = configure_extensions(app)

    register_security(app)
    register_error_handlers(app)
    register_health_route(app, limiter)
    register_site_routes(app)
    register_recruitment_routes(app, limiter)
    register_public_content_routes(app, limiter)
    register_admin_routes(app, limiter)
    register_site_content_routes(app, limiter)
    register_user_routes(app, limiter)
    register_major_routes(app, limiter)
    register_player_routes(app, limiter)
    register_season_routes(app, limiter)
    register_cli_commands(app)

    ensure_database_ready(app)

    return app


app = create_app()

if __name__ == "__main__":
    debug = (
        os.getenv("FLASK_DEBUG", "false").lower()
        in {"1", "true", "yes"}
    )

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=debug
    )