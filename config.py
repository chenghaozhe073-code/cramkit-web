import os

# Flask
SECRET_KEY = os.environ.get('SECRET_KEY', 'change-me-in-production')
DEBUG = os.environ.get('DEBUG', 'false').lower() == 'true'

# File upload
UPLOAD_FOLDER = os.environ.get('UPLOAD_FOLDER', '/tmp/cramkit/uploads')
MAX_CONTENT_LENGTH = 100 * 1024 * 1024  # 100MB max upload
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'txt', 'md'}

# Output
OUTPUT_FOLDER = os.environ.get('OUTPUT_FOLDER', '/tmp/cramkit/outputs')

# Database
DATABASE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'cramkit.db')

# DeepSeek API (OpenAI-compatible)
DEEPSEEK_API_KEY = os.environ.get('DEEPSEEK_API_KEY', '')
DEEPSEEK_MODEL = 'deepseek-chat'
DEEPSEEK_BASE_URL = 'https://api.deepseek.com'

# Quota
FREE_GENERATIONS_PER_IP = 1  # number of free tries per IP address

# Activation codes
ACTIVATION_HASH_SALT = os.environ.get('ACTIVATION_HASH_SALT', 'change-me-too')

# OCR
OCR_LANG = 'chi_sim'
OCR_TIMEOUT = 600  # 10 minutes max for OCR

# Task cleanup
JOB_RETENTION_HOURS = 24  # how long to keep generated files before cleanup
