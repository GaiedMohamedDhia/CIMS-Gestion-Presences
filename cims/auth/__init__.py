from flask import Blueprint

bp = Blueprint("auth", __name__)

from . import vues  # noqa: E402,F401
