"""New G6 instance only; persistent private secrets, PostgreSQL metadata."""
import json
from pathlib import Path
from urllib.parse import quote_plus
from superset.config import TALISMAN_CONFIG as DEFAULT_TALISMAN_CONFIG
private=json.loads(Path('/run/secrets/web.json').read_text())
SECRET_KEY=private['secret_key']
SQLALCHEMY_DATABASE_URI='postgresql+psycopg2://superset:'+quote_plus(private['postgres_password'])+'@metadata:5432/superset'
SQLALCHEMY_TRACK_MODIFICATIONS=False
WTF_CSRF_ENABLED=True
TALISMAN_ENABLED=True
# The browser uses HTTP inside a localhost-only encrypted SSH tunnel.
TALISMAN_CONFIG={**DEFAULT_TALISMAN_CONFIG,'force_https':False}
SESSION_COOKIE_HTTPONLY=True
SESSION_COOKIE_SAMESITE='Lax'
ENABLE_PROXY_FIX=False
ENABLE_CORS=False
ROW_LIMIT=10000
SQL_MAX_ROW=10000
SQLLAB_TIMEOUT=120
SUPERSET_WEBSERVER_TIMEOUT=150
FEATURE_FLAGS={'ALERT_REPORTS':False,'GLOBAL_ASYNC_QUERIES':False,'ENABLE_TEMPLATE_PROCESSING':False}
CACHE_CONFIG={'CACHE_TYPE':'SimpleCache','CACHE_DEFAULT_TIMEOUT':300}
DATA_CACHE_CONFIG={'CACHE_TYPE':'SimpleCache','CACHE_DEFAULT_TIMEOUT':300}
