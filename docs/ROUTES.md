# Routes

Tirées de l'application. Toute action qui modifie des données utilise POST avec un jeton CSRF.

## Accès (public)

| Adresse | Méthodes | Vue |
|---|---|---|
| `/activation` | GET | `auth.activation` |
| `/activation/photo` | GET | `auth.activation_photo` |
| `/activation/quitter` | POST | `auth.activation_quitter` |
| `/activation/statut` | GET | `auth.activation_statut` |
| `/forgot-password` | GET, POST | `auth.mot_de_passe_oublie` |
| `/forgot-password/code` | GET, POST | `auth.recuperation_code` |
| `/forgot-password/new` | GET, POST | `auth.recuperation_mot_de_passe` |
| `/login` | GET, POST | `auth.login` |
| `/login/code` | GET, POST | `auth.verifier_connexion` |
| `/logout` | POST | `auth.logout` |
| `/register` | GET, POST | `auth.register` |
| `/resend-code` | POST | `auth.renvoyer_code` |
| `/reset-password/<jeton>` | GET, POST | `auth.reinitialiser` |
| `/verify-email` | GET, POST | `auth.verifier_email` |

## Pages communes (compte connecté)

| Adresse | Méthodes | Vue |
|---|---|---|
| `/` | GET | `commun.index` |
| `/avatar/<int:utilisateur_id>` | GET | `commun.avatar` |
| `/mes-documents/<int:numero>` | GET | `commun.document` |
| `/notifications` | GET | `commun.notifications` |
| `/notifications/<int:numero>/lire` | POST | `commun.notification_lire` |
| `/notifications/tout-lire` | POST | `commun.notifications_lire` |
| `/pieces/<genre>/<int:numero>` | GET | `commun.piece` |
| `/profil` | GET | `commun.profil` |
| `/profil/avatar` | POST | `commun.avatar_modifier` |
| `/profil/avatar/supprimer` | POST | `commun.avatar_supprimer` |
| `/profil/banniere` | POST | `commun.banniere_modifier` |
| `/profil/banniere/image` | GET | `commun.banniere` |
| `/profil/banniere/supprimer` | POST | `commun.banniere_supprimer` |
| `/profil/deux-etapes` | POST | `commun.deux_etapes` |
| `/profil/modifier` | POST | `commun.profil_modifier` |
| `/profil/mot-de-passe` | POST | `commun.mot_de_passe` |
| `/profil/preferences` | POST | `commun.preferences` |
| `/profil/theme` | POST | `commun.theme` |
| `/verifier/<jeton>` | GET, POST | `commun.verifier` |

## Administration (rôle administrateur)

| Adresse | Méthodes | Vue |
|---|---|---|
| `/admin/absences` | GET | `admin.absences` |
| `/admin/absences/<int:numero>/annuler` | POST | `admin.absence_annuler` |
| `/admin/absences/<int:numero>/confirmer` | POST | `admin.absence_confirmer` |
| `/admin/absences/<int:numero>/decision` | POST | `admin.absence_decision` |
| `/admin/absences/<int:numero>/relancer` | POST | `admin.absence_relancer` |
| `/admin/absences/export.<format_>` | GET | `admin.absences_export` |
| `/admin/activations` | GET | `admin.activations` |
| `/admin/activations/<int:numero>/accepter` | POST | `admin.activation_accepter` |
| `/admin/activations/<int:numero>/refuser` | POST | `admin.activation_refuser` |
| `/admin/administrators` | GET | `admin.administrateurs` |
| `/admin/administrators/<int:numero>` | GET | `admin.administrateur` |
| `/admin/administrators/<int:numero>/permissions` | POST | `admin.administrateur_droits` |
| `/admin/administrators/<int:numero>/statut` | POST | `admin.administrateur_statut` |
| `/admin/audit` | GET | `admin.audit` |
| `/admin/audit/export.<format_>` | GET | `admin.audit_export` |
| `/admin/authorization/<int:numero>/respond` | POST | `admin.autorisation_repondre` |
| `/admin/authorizations` | GET | `admin.authorizations` |
| `/admin/backups/<nom>` | GET | `admin.backup_download` |
| `/admin/backups/create` | POST | `admin.backup_create` |
| `/admin/backups/restore` | POST | `admin.backup_restore` |
| `/admin/breaks` | GET | `admin.pauses` |
| `/admin/bulk-attendance` | GET | `admin.bulk_attendance` |
| `/admin/bulk-attendance` | POST | `admin.bulk_attendance_enregistrer` |
| `/admin/dashboard` | GET | `admin.dashboard` |
| `/admin/departments` | GET | `admin.departments` |
| `/admin/departments/<int:numero>/archive` | POST | `admin.department_archive` |
| `/admin/departments/save` | POST | `admin.department_save` |
| `/admin/documents` | GET | `admin.documents` |
| `/admin/documents/<int:numero>` | GET | `admin.document` |
| `/admin/documents/<int:numero>/sign` | POST | `admin.document_signer` |
| `/admin/emails` | GET | `admin.emails` |
| `/admin/emails/<int:numero>/apercu` | GET | `admin.email_apercu` |
| `/admin/emails/<int:numero>/renvoyer` | POST | `admin.email_renvoyer` |
| `/admin/employee/<int:numero>` | GET | `admin.employee_detail` |
| `/admin/employee/<int:numero>/edit` | GET, POST | `admin.employee_edit` |
| `/admin/employee/<int:numero>/email` | POST | `admin.employee_email` |
| `/admin/employee/<int:numero>/reset` | POST | `admin.employee_reset` |
| `/admin/employee/<int:numero>/statut` | POST | `admin.employee_statut` |
| `/admin/employee/add` | GET, POST | `admin.employee_add` |
| `/admin/employees` | GET | `admin.employees` |
| `/admin/employees/actions` | POST | `admin.employees_actions` |
| `/admin/employees/export.<format_>` | GET | `admin.employees_export` |
| `/admin/employees/import` | GET, POST | `admin.importer` |
| `/admin/employees/import/confirm` | POST | `admin.importer_confirmer` |
| `/admin/employees/import/modele.<format_>` | GET | `admin.importer_modele` |
| `/admin/holidays/<int:numero>/delete` | POST | `admin.holiday_delete` |
| `/admin/holidays/save` | POST | `admin.holiday_save` |
| `/admin/leave-types/<int:numero>/archive` | POST | `admin.leave_type_archive` |
| `/admin/leave-types/save` | POST | `admin.leave_type_save` |
| `/admin/leave/<int:numero>/respond` | POST | `admin.conge_repondre` |
| `/admin/leaves` | GET | `admin.leaves` |
| `/admin/presences` | GET | `admin.presences` |
| `/admin/presences/export.<format_>` | GET | `admin.presences_export` |
| `/admin/record-absence` | POST | `admin.record_absence` |
| `/admin/record-presence` | POST | `admin.record_presence` |
| `/admin/reports` | GET | `admin.reports` |
| `/admin/reports/export.<format_>` | GET | `admin.reports_export` |
| `/admin/schedules` | GET | `admin.schedules` |
| `/admin/schedules/<int:numero>/archive` | POST | `admin.schedule_archive` |
| `/admin/schedules/save` | POST | `admin.schedule_save` |
| `/admin/settings` | GET | `admin.settings` |
| `/admin/settings/<section>` | POST | `admin.settings_save` |
| `/admin/settings/email/test` | POST | `admin.email_test` |
| `/admin/settings/horaires/save` | POST | `admin.horaires_enregistrer` |
| `/admin/signature` | GET | `admin.signature` |
| `/admin/signature/delete/<quoi>` | POST | `admin.signature_retirer` |
| `/admin/signature/image/<quoi>` | GET | `admin.signature_image` |
| `/admin/signature/save` | POST | `admin.signature_enregistrer` |
| `/admin/terminals` | GET | `admin.terminaux` |
| `/admin/terminals/<int:numero>` | GET | `admin.terminal_detail` |
| `/admin/terminals/<int:numero>/<geste>` | POST | `admin.terminal_action` |
| `/admin/terminals/<int:numero>/associate` | POST | `admin.terminal_associer` |
| `/admin/terminals/<int:numero>/import` | POST | `admin.terminal_importer` |
| `/admin/terminals/<int:numero>/simulate` | POST | `admin.terminal_simuler` |
| `/admin/terminals/credentials/<int:numero>/delete` | POST | `admin.terminal_dissocier` |
| `/admin/terminals/save` | POST | `admin.terminal_enregistrer` |
| `/admin/verification` | GET | `admin.verification` |
| `/admin/verification/<int:numero>/<date>` | GET | `admin.verification_detail` |
| `/admin/verification/<int:numero>/<date>/<geste>` | POST | `admin.verification_decider` |

## Espace employé (rôle employé)

| Adresse | Méthodes | Vue |
|---|---|---|
| `/employee/absences` | GET | `employee.absences` |
| `/employee/absences/<int:numero>/justifier` | POST | `employee.justifier` |
| `/employee/authorizations` | GET | `employee.authorizations` |
| `/employee/authorizations/<int:numero>/cancel` | POST | `employee.autorisation_annuler` |
| `/employee/authorizations/new` | POST | `employee.autorisation_demander` |
| `/employee/breaks` | GET | `employee.mes_pauses` |
| `/employee/calendar` | GET | `employee.calendrier` |
| `/employee/dashboard` | GET | `employee.dashboard` |
| `/employee/documents` | GET | `employee.documents` |
| `/employee/leaves` | GET | `employee.leaves` |
| `/employee/leaves/<int:numero>/cancel` | POST | `employee.conge_annuler` |
| `/employee/leaves/new` | POST | `employee.conge_demander` |
| `/employee/pointage/<geste>` | POST | `employee.pointage` |
| `/employee/presences` | GET | `employee.presences` |

## Données JSON des pages

| Adresse | Méthodes | Vue |
|---|---|---|
| `/api/admin/direct` | GET | `api.direct` |
| `/api/admin/statistiques` | GET | `api.statistiques_admin` |
| `/api/calendrier` | GET | `api.calendrier` |
| `/api/employee/statistiques` | GET | `api.statistiques_employe` |
| `/api/employees` | GET | `api.employees` |
| `/api/jours-ouvrables` | GET | `api.jours_ouvrables` |
| `/api/notifications` | GET | `api.notifications` |
| `/api/recherche` | GET | `api.recherche` |

## Fichiers publics

| Adresse | Méthodes | Vue |
|---|---|---|
| `/static/<path:filename>` | GET | `static` |
