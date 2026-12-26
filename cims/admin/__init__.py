from flask import Blueprint, abort, request
from flask_login import current_user

bp = Blueprint("admin", __name__, url_prefix="/admin")

# Rubrique necessaire pour chaque page. Une page oubliee ici est refusee (voir test_droits_toutes_les_pages).
LIBRES = {"dashboard", "signature", "signature_enregistrer", "signature_retirer", "signature_image"}
DROITS = {
    "presences": ("presences", "presences_export", "record_presence", "bulk_attendance", "bulk_attendance_enregistrer", "absences",
                  "absences_export", "record_absence", "absence_decision", "absence_annuler", "absence_confirmer", "absence_relancer",
                  "verification", "verification_detail", "verification_decider", "pauses", "terminaux", "terminal_enregistrer",
                  "terminal_action", "terminal_associer", "terminal_dissocier", "terminal_importer", "terminal_simuler", "terminal_detail"),
    "demandes": ("authorizations", "leaves", "autorisation_repondre", "conge_repondre"),
    "employes": ("employees", "employees_export", "employee_add", "employee_edit", "employee_detail", "employee_statut",
                 "employees_actions", "employee_email", "employee_reset", "importer", "importer_confirmer", "importer_modele",
                 "activations", "activation_accepter", "activation_refuser"),
    "organisation": ("departments", "department_save", "department_archive", "schedules", "schedule_save", "schedule_archive",
                     "holiday_save", "holiday_delete", "leave_type_save", "leave_type_archive"),
    "rapports": ("reports", "reports_export", "documents", "document", "document_signer"),
    "systeme": ("audit", "audit_export", "emails", "email_apercu", "email_renvoyer", "settings", "settings_save", "email_test",
                "backup_create", "backup_download", "backup_restore", "horaires_enregistrer"),
    "administrateurs": ("administrateurs", "administrateur", "administrateur_droits", "administrateur_statut"),
}
RUBRIQUE = {page: rubrique for rubrique, pages in DROITS.items() for page in pages}


def accessible(point):
    """Le menu et la recherche ne proposent que les pages permises a l'administrateur connecte."""
    if not point.startswith("admin."):
        return True
    page = point[6:]
    return page in LIBRES or RUBRIQUE.get(page) in current_user.droits


@bp.before_request
def controler_droits():
    page = (request.endpoint or "").partition(".")[2]
    if not current_user.is_authenticated or not current_user.est_admin or page in LIBRES:
        return      # le decorateur de chaque vue traite les visiteurs et les employes
    if RUBRIQUE.get(page) not in current_user.droits:
        abort(403)


from . import activations, administrateurs, controle, demandes, employes, organisation, pointages, signature, systeme  # noqa: E402,F401
