import os
# Force TensorFlow to run on CPU to avoid Metal Performance Shaders (MPS) Graph crashes on Apple Silicon
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
try:
    import tensorflow as tf
    tf.config.set_visible_devices([], 'GPU')
except Exception:
    pass

import base64
import logging
import threading
from flask import Flask, render_template, redirect, url_for, session, jsonify, send_from_directory, Response
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config
from database.db_init import db
from database.models import UserModel

# Ensure log directory exists before configuring FileHandler
os.makedirs(Config.LOGS_DIR, exist_ok=True)

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(Config.LOGS_DIR, 'errors.log')),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Initialize Flask app
app = Flask(__name__)
app.config.from_object(Config)

# Trust reverse-proxy headers (X-Forwarded-Proto/For/Host) on Render
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

# Enable Cross-Origin Resource Sharing
cors_origins = Config.CORS_ORIGINS
if isinstance(cors_origins, str) and ',' in cors_origins:
    cors_origins = [origin.strip() for origin in cors_origins.split(',') if origin.strip()]
CORS(app, resources={r"/*": {"origins": cors_origins}})

# Register Blueprints
from routes.auth_routes import auth_bp
from routes.teacher_routes import teacher_bp
from routes.student_routes import student_bp
from routes.attendance_routes import attendance_bp
from routes.report_routes import report_bp

app.register_blueprint(auth_bp)
app.register_blueprint(teacher_bp)
app.register_blueprint(student_bp)
app.register_blueprint(attendance_bp)
app.register_blueprint(report_bp)

# Health Check endpoint for Render
@app.route('/health')
def health():
    return jsonify({"status": "ok"}), 200

# Profile photo serving with MongoDB backup fallback for ephemeral filesystems (e.g., Render)
@app.route('/static/uploads/profile_photos/<path:filename>')
def serve_profile_photo(filename):
    safe_name = os.path.basename(filename)
    file_path = os.path.join(Config.UPLOAD_FOLDER, safe_name)
    if os.path.isfile(file_path):
        return send_from_directory(Config.UPLOAD_FOLDER, safe_name)

    # Fallback: restore from MongoDB photo_data if present
    try:
        if db is not None:
            rel_path = f"static/uploads/profile_photos/{safe_name}"
            student = db.students.find_one({"photo_path": rel_path}, {"photo_data": 1})
            if student and student.get("photo_data"):
                raw_b64 = student["photo_data"]
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                img_bytes = base64.b64decode(raw_b64)
                os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
                with open(file_path, "wb") as f:
                    f.write(img_bytes)
                return Response(img_bytes, mimetype="image/jpeg")
    except Exception as e:
        logger.warning(f"Failed restoring profile photo {safe_name} from DB: {e}")

    default_dir = os.path.join(Config.BASE_DIR, 'static', 'images')
    if os.path.isfile(os.path.join(default_dir, 'default_profile.png')):
        return send_from_directory(default_dir, 'default_profile.png')
    return jsonify({"error": "Profile photo not found"}), 404

# Root route logic
@app.route('/')
def index():
    if 'user_id' in session:
        if session.get('role') == 'teacher':
            return redirect(url_for('teacher.dashboard'))
        elif session.get('role') == 'student':
            return redirect(url_for('student.dashboard'))
    return redirect(url_for('auth.login'))

@app.errorhandler(404)
def page_not_found(e):
    return render_template('base.html', error_title="404 - Page Not Found", error_message="The page you are looking for does not exist."), 404

@app.errorhandler(500)
def server_error(e):
    return render_template('base.html', error_title="500 - Internal Server Error", error_message="An internal server error occurred. Please check the logs."), 500

# Setup Seed Data on startup (thread-safe)
_seed_lock = threading.Lock()

@app.before_request
def setup_seed_data():
    if getattr(app, '_seed_done', False):
        return
    with _seed_lock:
        if getattr(app, '_seed_done', False):
            return
        app._seed_done = True
        if db is not None:
            try:
                teacher = db.users.find_one({"role": "teacher"})
                if not teacher:
                    logger.info("No teacher user found. Creating default admin teacher...")
                    UserModel.create_user(
                        email=Config.ADMIN_EMAIL,
                        password=Config.ADMIN_PASSWORD,
                        role="teacher"
                    )
                    logger.info(f"Default teacher seeded: {Config.ADMIN_EMAIL}")
            except Exception as e:
                logger.error(f"Error seeding database data: {e}")

def preload_ml_models():
    """Preload ML models once at worker boot when PRELOAD_MODELS=true."""
    try:
        from services.face_detection.mtcnn_detector import get_detector
        from services.face_recognition.facenet_model import get_embedder
        from services.anti_spoofing.face_mesh_ear import FaceMeshEarDetector
        logger.info("Preloading ML models (MTCNN, FaceNet, FaceMesh TFLite)...")
        get_detector()
        get_embedder()
        FaceMeshEarDetector.get_instance()
        logger.info("All ML models preloaded successfully.")
    except Exception as e:
        logger.error(f"Failed to preload ML models: {e}")

if Config.PRELOAD_MODELS:
    preload_ml_models()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5001))
    debug = os.environ.get('FLASK_DEBUG', 'False').lower() in ('1', 'true', 'yes')
    logger.info(f"Starting Smart Attendance Application Server on port {port} (debug={debug})...")
    app.run(host='0.0.0.0', port=port, debug=debug)
