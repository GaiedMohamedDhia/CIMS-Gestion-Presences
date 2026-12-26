from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def role_requis(role):
    def decorateur(vue):
        @wraps(vue)
        @login_required
        def enveloppe(*args, **kwargs):
            if current_user.role != role:
                abort(403)
            return vue(*args, **kwargs)
        return enveloppe
    return decorateur


admin_requis = role_requis("admin")
employe_requis = role_requis("employee")
