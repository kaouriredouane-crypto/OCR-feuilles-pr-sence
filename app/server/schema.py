"""Schéma de la base (ARCHITECTURE § 3). Migrations numérotées : ne jamais modifier une migration publiée,
en ajouter une nouvelle."""

M1 = """
CREATE TABLE settings (
  key TEXT PRIMARY KEY, value_json TEXT, updated_at TEXT);
CREATE TABLE user_account (
  id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, display_name TEXT, role TEXT NOT NULL DEFAULT 'admin',
  created_at TEXT, last_login TEXT);
CREATE TABLE field_mapping (
  id INTEGER PRIMARY KEY, version INTEGER NOT NULL, created_at TEXT, header_signature TEXT,
  mapping_json TEXT NOT NULL, is_current INTEGER NOT NULL DEFAULT 0);
CREATE TABLE si_import (
  id INTEGER PRIMARY KEY, imported_at TEXT, filename TEXT, sha256 TEXT, sheet TEXT, mapping_id INTEGER,
  n_rows INTEGER DEFAULT 0, n_new INTEGER DEFAULT 0, n_modified INTEGER DEFAULT 0, n_exited INTEGER DEFAULT 0,
  n_unchanged INTEGER DEFAULT 0, state TEXT NOT NULL DEFAULT 'brouillon', processing_started INTEGER DEFAULT 0,
  headers_json TEXT, draft_json TEXT, undo_json TEXT, committed_at TEXT, cancelled_at TEXT);
CREATE TABLE teacher (
  id INTEGER PRIMARY KEY, identity_kind TEXT, matricule TEXT, cin_si TEXT, passeport TEXT,
  nom TEXT, prenom TEXT, name_key TEXT, departement TEXT, pole TEXT, statut_si TEXT, grade_si TEXT,
  status TEXT NOT NULL DEFAULT 'actif', first_import_id INTEGER, last_seen_import_id INTEGER,
  exited_import_id INTEGER, created_at TEXT, updated_at TEXT);
CREATE INDEX ix_teacher_status ON teacher(status, departement);
CREATE INDEX ix_teacher_cin ON teacher(cin_si);
CREATE INDEX ix_teacher_mat ON teacher(matricule);
CREATE INDEX ix_teacher_name ON teacher(name_key);
CREATE TABLE si_record (
  id INTEGER PRIMARY KEY, import_id INTEGER NOT NULL REFERENCES si_import(id), teacher_id INTEGER NOT NULL
  REFERENCES teacher(id), row_number INTEGER, raw_json TEXT NOT NULL, mapped_json TEXT NOT NULL,
  UNIQUE(import_id, teacher_id));
CREATE INDEX ix_si_record_teacher ON si_record(teacher_id, import_id);
CREATE TABLE si_change (
  id INTEGER PRIMARY KEY, import_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL, kind TEXT NOT NULL,
  field TEXT, old_value TEXT, new_value TEXT);
CREATE INDEX ix_si_change ON si_change(import_id, teacher_id);
CREATE TABLE duplicate_candidate (
  id INTEGER PRIMARY KEY, import_id INTEGER, teacher_a INTEGER, teacher_b INTEGER, reason TEXT,
  details_json TEXT, state TEXT NOT NULL DEFAULT 'à confirmer', decided_at TEXT);
CREATE TABLE source_bundle (
  id INTEGER PRIMARY KEY, imported_at TEXT, filename TEXT, original_path TEXT, sha256 TEXT, size INTEGER,
  n_files INTEGER DEFAULT 0, n_ignored INTEGER DEFAULT 0, n_new_files INTEGER DEFAULT 0, ignored_json TEXT,
  state TEXT NOT NULL DEFAULT 'en cours', progress INTEGER DEFAULT 0, total INTEGER DEFAULT 0, error TEXT);
CREATE TABLE document (
  id INTEGER PRIMARY KEY, bundle_id INTEGER REFERENCES source_bundle(id), rel_path TEXT NOT NULL,
  cache_key TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER, ext TEXT, piece_path TEXT,
  replaced_by INTEGER, created_at TEXT);
CREATE INDEX ix_document_path ON document(rel_path);
CREATE INDEX ix_document_sha ON document(sha256);
CREATE TABLE document_link (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES document(id), teacher_id INTEGER NOT NULL
  REFERENCES teacher(id), kind TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT,
  UNIQUE(document_id, teacher_id, kind));
CREATE INDEX ix_link_teacher ON document_link(teacher_id, active);
CREATE TABLE page (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES document(id), page_no INTEGER, typ TEXT,
  method TEXT, conf REAL, rot INTEGER, script TEXT, sig_json TEXT, zones_json TEXT,
  UNIQUE(document_id, page_no));
CREATE TABLE ocr_job (
  id INTEGER PRIMARY KEY, created_at TEXT, scope TEXT, state TEXT NOT NULL DEFAULT 'en attente',
  total INTEGER DEFAULT 0, done INTEGER DEFAULT 0, errors INTEGER DEFAULT 0, files_total INTEGER DEFAULT 0,
  files_done INTEGER DEFAULT 0, started_at TEXT, finished_at TEXT);
CREATE TABLE ocr_task (
  id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES ocr_job(id), teacher_id INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'en attente', n_files INTEGER DEFAULT 0, n_done INTEGER DEFAULT 0,
  error TEXT, started_at TEXT, finished_at TEXT);
CREATE INDEX ix_task_job ON ocr_task(job_id, state);
CREATE TABLE result (
  id INTEGER PRIMARY KEY, teacher_id INTEGER NOT NULL REFERENCES teacher(id), job_id INTEGER, computed_at TEXT,
  engine_version TEXT, values_json TEXT, doubtful_json TEXT, notes_json TEXT, detail_json TEXT,
  score INTEGER, grade_etat TEXT, contrat_etat TEXT, banque_etat TEXT, rib_score INTEGER,
  n_files INTEGER, is_current INTEGER NOT NULL DEFAULT 1);
CREATE INDEX ix_result_teacher ON result(teacher_id, is_current);
CREATE TABLE override (
  id INTEGER PRIMARY KEY, teacher_id INTEGER NOT NULL, field TEXT NOT NULL, old_value TEXT, new_value TEXT,
  ocr_value TEXT, comment TEXT, verified INTEGER DEFAULT 0, created_at TEXT, user_id INTEGER,
  active INTEGER NOT NULL DEFAULT 1);
CREATE INDEX ix_override_teacher ON override(teacher_id, active);
CREATE TABLE validation (
  id INTEGER PRIMARY KEY, teacher_id INTEGER NOT NULL, validated_at TEXT, comment TEXT, user_id INTEGER,
  snapshot_json TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE INDEX ix_validation_teacher ON validation(teacher_id, active);
CREATE TABLE anomaly (
  id INTEGER PRIMARY KEY, teacher_id INTEGER, type TEXT NOT NULL, severity TEXT, field TEXT, message TEXT,
  fingerprint TEXT UNIQUE, state TEXT NOT NULL DEFAULT 'ouverte', reason TEXT, created_at TEXT, updated_at TEXT);
CREATE INDEX ix_anomaly_state ON anomaly(state, type);
CREATE TABLE export_template (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE, fields_json TEXT, filters_json TEXT, format TEXT,
  mask_sensitive INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT);
CREATE TABLE share (
  id INTEGER PRIMARY KEY, recipient TEXT, sections_json TEXT, filters_json TEXT, show_cin INTEGER DEFAULT 0,
  show_rib INTEGER DEFAULT 0, allow_pieces INTEGER DEFAULT 0, token_hash TEXT UNIQUE, created_at TEXT,
  expires_at TEXT, revoked_at TEXT, last_access_at TEXT);
CREATE TABLE share_access (
  id INTEGER PRIMARY KEY, share_id INTEGER, at TEXT, ip TEXT, section TEXT, path TEXT);
CREATE TABLE referential_version (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, version INTEGER NOT NULL, content_json TEXT, comment TEXT,
  created_at TEXT, is_current INTEGER NOT NULL DEFAULT 0);
CREATE TABLE audit_log (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, user_id INTEGER, action TEXT NOT NULL, object_type TEXT,
  object_id TEXT, details_json TEXT, ip TEXT);
CREATE INDEX ix_audit_at ON audit_log(at)
"""

# Version 2.1 (25/11/2026) : périodes, listes d'activité, historique des autorisations (D-055 à D-058)
M2 = """
CREATE TABLE period (
  id INTEGER PRIMARY KEY, annee TEXT NOT NULL, semestre TEXT NOT NULL DEFAULT '', created_at TEXT,
  UNIQUE(annee, semestre));
CREATE TABLE activity_import (
  id INTEGER PRIMARY KEY, imported_at TEXT, committed_at TEXT, cancelled_at TEXT, filename TEXT, sha256 TEXT,
  mode TEXT, period_id INTEGER, state TEXT NOT NULL DEFAULT 'brouillon', headers_json TEXT, draft_json TEXT,
  summary_json TEXT);
CREATE TABLE activity (
  id INTEGER PRIMARY KEY, period_id INTEGER NOT NULL REFERENCES period(id), teacher_id INTEGER REFERENCES teacher(id),
  import_id INTEGER NOT NULL REFERENCES activity_import(id), row_number INTEGER, nom TEXT, prenom TEXT, cin TEXT,
  pole TEXT, departement TEXT, raw_json TEXT, mapped_json TEXT, active INTEGER NOT NULL DEFAULT 1,
  removed_by_import INTEGER, created_at TEXT);
CREATE INDEX ix_activity_period ON activity(period_id, active);
CREATE INDEX ix_activity_teacher ON activity(teacher_id, active);
CREATE TABLE authorization_doc (
  id INTEGER PRIMARY KEY, teacher_id INTEGER NOT NULL REFERENCES teacher(id), result_id INTEGER, file TEXT,
  page INTEGER, annee TEXT, annee_source TEXT, date TEXT, total_h TEXT, h_sem TEXT, semaines TEXT,
  encadrement INTEGER DEFAULT 0, created_at TEXT);
CREATE INDEX ix_authorization_teacher ON authorization_doc(teacher_id);
CREATE INDEX ix_authorization_annee ON authorization_doc(annee);
ALTER TABLE result ADD COLUMN aut_scanned INTEGER NOT NULL DEFAULT 0
"""

# Phase 2 (26/11/2026) : données lues sur la carte (contrôle croisé), fusion des doublons, sauvegardes
M3 = """
ALTER TABLE result ADD COLUMN extra_json TEXT;
UPDATE result SET aut_scanned=0;
ALTER TABLE teacher ADD COLUMN merged_into INTEGER;
ALTER TABLE anomaly ADD COLUMN severity_rank INTEGER NOT NULL DEFAULT 1;
ALTER TABLE anomaly ADD COLUMN resolved_at TEXT;
CREATE INDEX ix_anomaly_teacher ON anomaly(teacher_id)
"""

# 2.2.1 (26/11/2026) : qualité de l'extrait SI — exclusions définitives mémorisées, cas confirmés (D-067)
M4 = """
CREATE TABLE si_exclusion (
  id INTEGER PRIMARY KEY, teacher_id INTEGER, kind TEXT NOT NULL, value TEXT NOT NULL, label TEXT, reason TEXT,
  created_at TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE INDEX ix_si_exclusion ON si_exclusion(kind, value, active);
ALTER TABLE teacher ADD COLUMN quality_ok INTEGER NOT NULL DEFAULT 0
"""

# Phase 3 : instantanés pour l'évolution import après import (tableau de bord)
M5 = """
CREATE TABLE dashboard_snapshot (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, event TEXT, actifs INTEGER, nouveaux INTEGER, sortis INTEGER,
  traites INTEGER, complets INTEGER, valides INTEGER)
"""

# Version 3.1 : journal des opérations (annuler / rétablir / modifier toute action de l'utilisateur, D-081)
M6 = """
CREATE TABLE operation (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL, details_json TEXT,
  reversible INTEGER NOT NULL DEFAULT 1, reason TEXT, state TEXT NOT NULL DEFAULT 'active', undo_of TEXT,
  undone_by INTEGER, undone_at TEXT, n_changes INTEGER DEFAULT 0, user_id INTEGER);
CREATE INDEX ix_operation_at ON operation(at);
CREATE TABLE op_change (
  id INTEGER PRIMARY KEY, op_id INTEGER NOT NULL, tbl TEXT NOT NULL, row_id INTEGER NOT NULL, before_json TEXT,
  after_json TEXT);
CREATE INDEX ix_op_change_op ON op_change(op_id);
CREATE INDEX ix_op_change_row ON op_change(tbl, row_id);
CREATE TABLE op_teacher (op_id INTEGER NOT NULL, teacher_id INTEGER NOT NULL, PRIMARY KEY(op_id, teacher_id));
CREATE INDEX ix_op_teacher ON op_teacher(teacher_id)
"""

# Version 3.3 : type de page imposé à la main (reclassement d'une pièce, ajout d'une pièce sur un champ) et indicateurs
# complets mémorisés à chaque instantané du tableau de bord (tendances). Ajouts seulement.
M7 = """
CREATE TABLE page_type_override (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, page_no INTEGER, typ TEXT NOT NULL, created_at TEXT,
  active INTEGER NOT NULL DEFAULT 1);
CREATE INDEX ix_page_type_override ON page_type_override(document_id, active);
ALTER TABLE dashboard_snapshot ADD COLUMN kpis_json TEXT
"""

# Version 3.4 : réserve des fichiers non attribués (enseignant absent de l'extrait SI), correspondances trouvées à la
# relecture (nom du fichier, contenu lu : CIN, nom et prénom), erreurs de lecture des fichiers en réserve. Ajouts seulement.
M8 = """
CREATE TABLE document_reserve (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES document(id), motif TEXT, created_at TEXT,
  active INTEGER NOT NULL DEFAULT 1, UNIQUE(document_id));
CREATE TABLE reserve_match (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES document(id), teacher_id INTEGER NOT NULL
  REFERENCES teacher(id), reason TEXT, state TEXT NOT NULL, created_at TEXT, decided_at TEXT,
  UNIQUE(document_id, teacher_id));
CREATE INDEX ix_reserve_match_state ON reserve_match(state, document_id);
CREATE TABLE reserve_read_error (document_id INTEGER PRIMARY KEY, error TEXT, at TEXT)
"""

# Version 3.5 : profils ajoutés à la main (gardés puis fusionnés au SI), nom / prénom saisis à la main (protégés des
# imports SI), statut actif / inactif imposé par période (conflit signalé si une liste importée dit l'inverse).
M9 = """
ALTER TABLE teacher ADD COLUMN origin TEXT;
ALTER TABLE teacher ADD COLUMN name_manual INTEGER NOT NULL DEFAULT 0;
CREATE TABLE activity_override (
  id INTEGER PRIMARY KEY, teacher_id INTEGER NOT NULL REFERENCES teacher(id), period_id INTEGER NOT NULL
  REFERENCES period(id), is_active INTEGER NOT NULL, motif TEXT, created_at TEXT, enabled INTEGER NOT NULL DEFAULT 1,
  conflict_import_id INTEGER, UNIQUE(teacher_id, period_id));
CREATE INDEX ix_activity_override ON activity_override(period_id, enabled)
"""

# Version 3.12 : dossier de pièces partagé (Drive) réimporté en entier — fichier déplacé / renommé reconnu à son
# contenu (l'ancienne entrée est remplacée), fichier disparu du dossier signalé (« absent du dernier import »).
M10 = """
ALTER TABLE document ADD COLUMN absent_since TEXT;
ALTER TABLE source_bundle ADD COLUMN n_moved INTEGER DEFAULT 0;
ALTER TABLE source_bundle ADD COLUMN n_absent INTEGER DEFAULT 0
"""

# Version 3.18 (D-127, accord du 19/12/2026) : relances aux enseignants — trace de chaque relance (pièces demandées,
# langues, date limite, lettre ou courriel). Ajout seulement.
M11 = """
CREATE TABLE relance (
  id INTEGER PRIMARY KEY, teacher_id INTEGER NOT NULL REFERENCES teacher(id), created_at TEXT NOT NULL,
  channel TEXT NOT NULL, langs TEXT NOT NULL, items_json TEXT NOT NULL, due_date TEXT NOT NULL, comment TEXT);
CREATE INDEX ix_relance_teacher ON relance(teacher_id, created_at)
"""

# Version 3.23 (D-132, accord du 20/12/2026) : clôture d'année — archive figée de l'année (lignes de la liste,
# tableau de bord, états de paiement), compressée, en lecture seule. Ajout seulement.
M12 = """
CREATE TABLE year_archive (
  id INTEGER PRIMARY KEY, annee TEXT NOT NULL, closed_at TEXT NOT NULL, summary_json TEXT NOT NULL,
  data TEXT NOT NULL);
CREATE INDEX ix_year_archive ON year_archive(annee)
"""

# Version 3.28.2 (D-139, accord du 23/12/2026) : dates des fichiers reçus — date du fichier (dernière modification) et
# arrivée sur ce PC (dossier surveillé). NULL pour les pièces importées avant. Ajout seulement.
M13 = """
ALTER TABLE document ADD COLUMN file_date TEXT;
ALTER TABLE document ADD COLUMN arrived_at TEXT
"""

MIGRATIONS = [(1, M1), (2, M2), (3, M3), (4, M4), (5, M5), (6, M6), (7, M7), (8, M8), (9, M9), (10, M10), (11, M11),
              (12, M12), (13, M13)]
