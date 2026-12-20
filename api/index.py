import os

os.environ.setdefault("DATABASE_PATH", "/tmp/mindpair.db")

from app import app
