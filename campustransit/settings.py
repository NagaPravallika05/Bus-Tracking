"""
Django settings for CampusTransit — College Bus Smart Seat Management & Live Tracking System.
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'unsafe-dev-key-change-in-production',
)
IS_VERCEL = os.environ.get('VERCEL', '').lower() in ('1', 'true', 'yes') or bool(os.environ.get('VERCEL_URL'))
DEBUG = os.environ.get('DJANGO_DEBUG', 'False' if IS_VERCEL else 'True').lower() in ('1', 'true', 'yes')
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
    if h.strip()
]
_render_host = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

# Auto-allow Vercel preview & production domains when deployed on Vercel
_vercel_hosts = []
if IS_VERCEL:
    _vercel_hosts.append('.vercel.app')
for _env_key in ('VERCEL_URL', 'VERCEL_BRANCH_URL', 'VERCEL_PROJECT_PRODUCTION_URL'):
    _vh = os.environ.get(_env_key, '').strip().removeprefix('https://').removeprefix('http://').rstrip('/')
    if _vh:
        _vercel_hosts.append(_vh)
for _vh in _vercel_hosts:
    if _vh not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_vh)

INSTALLED_APPS = [
    'daphne',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party
    'rest_framework',
    'channels',
    # Local apps
    'accounts',
    'routes',
    'buses',
    'seats',
    'trips',
    'tracking',
    'dashboard',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'accounts.demo_middleware.ClientDemoGuardMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'campustransit.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'dashboard.context_processors.transit_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'campustransit.wsgi.application'
ASGI_APPLICATION = 'campustransit.asgi.application'

# Database: DATABASE_URL (Supabase / Render / Neon / Railway) or PostgreSQL env vars;
# SQLite only when USE_SQLITE=1 for local development.
DATABASE_URL = (
    os.environ.get('DATABASE_URL', '').strip()
    or os.environ.get('POSTGRES_URL', '').strip()
    or os.environ.get('POSTGRES_URL_NON_POOLING', '').strip()
)
USE_SQLITE = os.environ.get('USE_SQLITE', '0').lower() in ('1', 'true', 'yes')
if DATABASE_URL:
    _db = urlparse(DATABASE_URL)
    if _db.scheme not in ('postgres', 'postgresql'):
        raise ImproperlyConfigured(
            'DATABASE_URL must be a PostgreSQL connection string (postgresql:// or postgres://), '
            'not an https:// Supabase project URL.'
        )
    _db_host = _db.hostname or '127.0.0.1'
    _db_port = _db.port or 5432
    _db_query = parse_qs(_db.query)
    _is_local_db = _db_host in ('127.0.0.1', 'localhost', '::1')
    _sslmode = (
        _db_query.get('sslmode', [None])[0]
        or os.environ.get('DB_SSLMODE', '').strip()
        or ('prefer' if _is_local_db else 'require')
    )
    _db_options = {
        'sslmode': _sslmode,
        'connect_timeout': int(os.environ.get('DB_CONNECT_TIMEOUT', '10')),
    }
    # psycopg3 server-side prepared statements conflict with PgBouncer / Supabase transaction pooler (:6543).
    _use_pooler = (
        _db_port == 6543
        or 'pooler.supabase.com' in _db_host
        or os.environ.get('DB_DISABLE_PREPARED_STATEMENTS', '0').lower() in ('1', 'true', 'yes')
    )
    if _use_pooler:
        _db_options['prepare_threshold'] = None
    _conn_max_age = 0 if IS_VERCEL else int(os.environ.get('DB_CONN_MAX_AGE', '60'))
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': unquote(_db.path.lstrip('/')) or 'postgres',
            'USER': unquote(_db.username) if _db.username else '',
            'PASSWORD': unquote(_db.password) if _db.password else '',
            'HOST': _db_host,
            'PORT': str(_db_port),
            'CONN_MAX_AGE': _conn_max_age,
            'CONN_HEALTH_CHECKS': _conn_max_age > 0,
            'OPTIONS': _db_options,
        }
    }
elif USE_SQLITE:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
            'OPTIONS': {'timeout': 20},
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME', 'campustransit'),
            'USER': os.environ.get('DB_USER', 'postgres'),
            'PASSWORD': os.environ.get('DB_PASSWORD', 'postgres'),
            'HOST': os.environ.get('DB_HOST', '127.0.0.1'),
            'PORT': os.environ.get('DB_PORT', '5432'),
            'CONN_MAX_AGE': 0 if IS_VERCEL else 60,
        }
    }

# Channels layer: Redis in production if REDIS_URL is configured; InMemory for local dev.
REDIS_URL = os.environ.get('REDIS_URL', '').strip()
if REDIS_URL:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {'hosts': [REDIS_URL]},
        }
    }
else:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels.layers.InMemoryChannelLayer',
        }
    }

AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if (DEBUG or IS_VERCEL)
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        )
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/login/'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'EXCEPTION_HANDLER': 'campustransit.exceptions.api_exception_handler',
}

# CampusTransit domain configuration
GPS_STALE_SECONDS = int(os.environ.get('GPS_STALE_SECONDS', 30))
GPS_OFFLINE_SECONDS = int(os.environ.get('GPS_OFFLINE_SECONDS', 120))
DEFAULT_BUS_SPEED_KMH = float(os.environ.get('DEFAULT_BUS_SPEED_KMH', 22))
PICKUP_MATCH_RADIUS_KM = float(os.environ.get('PICKUP_MATCH_RADIUS_KM', 2.5))

# Map tile provider: default to keyless Esri World Topo Map (avoids OSM volunteer tile 418/403 blocks).
# Note: Esri ArcGIS uses {z}/{y}/{x}. Override MAP_TILE_URL / MAP_TILE_ATTRIBUTION / MAP_TILE_API_KEY in .env
# to use any other provider (e.g., MapTiler, Mapbox, Thunderforest, CARTO with API key, or self-hosted OSM).
MAP_TILE_URL = os.environ.get(
    'MAP_TILE_URL',
    os.environ.get(
        'OSM_TILE_URL_OVERRIDE',
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',
    ),
)
MAP_TILE_ATTRIBUTION = os.environ.get(
    'MAP_TILE_ATTRIBUTION',
    'Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ, TomTom, Intermap, iPC, USGS, FAO, NPS, NRCAN, GeoBase, Kadaster NL, Ordnance Survey, Esri Japan, METI, Esri China (Hong Kong), and the GIS User Community',
)
MAP_TILE_API_KEY = os.environ.get('MAP_TILE_API_KEY', '').strip()
MAP_TILE_SUBDOMAINS = os.environ.get('MAP_TILE_SUBDOMAINS', 'abc').strip()
OSM_TILE_URL = MAP_TILE_URL

# Actual road geometry routing (OSRM compatible; configurable for self-hosted instance)
OSRM_BASE_URL = os.environ.get('OSRM_BASE_URL', 'https://router.project-osrm.org').rstrip('/')

# College destination & default regional center (Tadepalligudem, West Godavari, Andhra Pradesh, India).
# Override via .env or Admin -> Settings without changing application code.
COLLEGE_NAME = os.environ.get('COLLEGE_NAME', 'College Campus — Tadepalligudem, West Godavari, AP')
COLLEGE_LATITUDE = float(os.environ.get('COLLEGE_LATITUDE', 16.8145))
COLLEGE_LONGITUDE = float(os.environ.get('COLLEGE_LONGITUDE', 81.5269))

# Email backend for Forgot Password / Password Reset flow (console in dev; SMTP in production).
EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend',
).strip()
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', 587))
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True').lower() in ('1', 'true', 'yes')
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
# Quick demo login buttons on /login/ — STRICTLY disabled in production (DEBUG=False)
# so students cannot bypass authentication or escalate to Driver / Head accounts.
DEMO_LOGIN_ENABLED = DEBUG and os.environ.get('DEMO_LOGIN_ENABLED', 'True').lower() in ('1', 'true', 'yes')

# Professional Client Demo Mode (/demo/) — in production, requires BOTH
# CLIENT_DEMO_ENABLED=True AND a non-empty CLIENT_DEMO_ACCESS_CODE.
CLIENT_DEMO_ENABLED = os.environ.get(
    'CLIENT_DEMO_ENABLED',
    'True' if DEBUG else 'False',
).lower() in ('1', 'true', 'yes')
CLIENT_DEMO_ACCESS_CODE = os.environ.get('CLIENT_DEMO_ACCESS_CODE', '').strip()

DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'noreply@campustransit.edu')

# Send origin referrer on cross-origin tile requests while preserving full-path privacy
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        'DJANGO_CSRF_TRUSTED_ORIGINS',
        'http://localhost:8000,http://127.0.0.1:8000',
    ).split(',')
    if o.strip()
]
if _render_host:
    _render_origin = f'https://{_render_host}'
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)
if IS_VERCEL:
    for _vo in ['https://*.vercel.app'] + [f'https://{h}' for h in _vercel_hosts if not h.startswith('.')]:
        if _vo not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_vo)

# Support HTTPS reverse proxies (Render, Railway, etc.)
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', '1').lower() in ('1', 'true', 'yes')
    SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
