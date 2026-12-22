"""Settings used only by the hidden frontend tests: same app, fresh SQLite file and media dir, any host allowed."""
import os

from config.settings import *  # noqa: F401,F403
from config.settings import DATABASES as _DB

DATABASES = {"default": dict(_DB["default"], ENGINE="django.db.backends.sqlite3", NAME=os.environ["HIDDEN_DB_PATH"])}
ALLOWED_HOSTS = ["*"]
DEBUG = True
MEDIA_ROOT = os.environ["HIDDEN_MEDIA_ROOT"]
