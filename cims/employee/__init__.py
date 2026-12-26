from flask import Blueprint

bp = Blueprint("employee", __name__, url_prefix="/employee")

from . import vues  # noqa: E402,F401
