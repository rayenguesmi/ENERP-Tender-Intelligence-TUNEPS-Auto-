# Analyse d'Écarts (Gap Analysis) — ENERP Tender Intelligence

**Objectif de référence** : Solution interne de veille, qualification et suivi des appels d'offres tunisiens **fiable, observable, sécurisée et prête pour la production**, tout en conservant le dépôt et la signature des offres strictement humains.

**Légende des priorités** :
* **P0 (Critique / Bloquant production)** : sécurité, intégrité des données, disponibilité.
* **P1 (Haute valeur métier / Fiabilité)** : automatisation de la veille, alertes d'échéances, observabilité, tests.
* **P2 (Optimisation / Confort)** : IA, scoring avancé, extraction PDF, workflow enrichi.

---

## Tableau de synthèse par domaine

| Domaine | État actuel | Écart par rapport à l'objectif « impeccable » | Priorité | Effort estimé |
| :--- | :--- | :--- | :--- | :--- |
| **1. Sécurité** | JWT + Argon2 + RBAC (5 rôles) + `AuditLog` ; `/signup` bloqué ; `/test-email/` restreint à `development`. | Secrets par défaut (`changethis`) encore tolérés hors prod sans garde-fou strict au démarrage ; pas de rate-limiting sur `/login/access-token` ; pas de rotation/révocation de tokens (refresh tokens / blacklist) ; `AuditLog` ne couvre pas encore toutes les mutations sensibles (suppression tender/document, login échoué). | **P0** | 2–3 jours |
| **2. Sauvegardes (Backups)** | Volume Docker PostgreSQL + stockage local `backend/storage/documents/`. | Aucune stratégie automatisée de sauvegarde (`pg_dump` chiffré + synchronisation `storage/documents/`) ni test de restauration documenté. | **P0** | 1–2 jours |
| **3. Déploiement & Secrets** | `compose.yml` + `compose.deploy.yml` (Traefik + Let's Encrypt) ; `Adminer` retiré. | Pas de `restart: unless-stopped` / limites CPU-RAM dans `compose.yml` ; pas de volume persistant dédié pour `backend/storage/` dans `compose.yml` (risque de perte des PDF lors d'un `docker compose up --build`). | **P0** | 0,5–1 jour |
| **4. Notifications & Échéances (`scheduler/`)** | `backend/app/scheduler/__init__.py` vide ; `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` pré-câblés dans `config.py`. | Aucune collecte planifiée automatique (cron/APScheduler) ni alerte proactive pour les échéances proches (`J-7`, `J-3`, `J-1`) ou nouveaux avis qualifiés (Email / Telegram / UI). | **P1** | 3–5 jours |
| **5. Fiabilité du collecteur TUNEPS** | Client `httpx` robuste, certificat intermédiaire, watermark `publicDt`, verrou anti-concurrence, gestion `BLOCKED`. | Pas de circuit-breaker persistant ni d'alerte automatique si TUNEPS change son contrat JSON ou retourne `BLOCKED` ; budget `max_requests_per_run` fixe ; pas de téléchargement automatique des cahiers des charges publics si disponibles. | **P1** | 2–3 jours |
| **6. Observabilité** | Logs structurés JSON avec masquage des secrets ; Sentry conditionnel ; `/utils/health-check/detailed/`. | Pas de métriques Prometheus/OpenTelemetry (durée des runs, taux d'erreur TUNEPS, latence API) ; pas d'alerting sur échec de collecte ou saturation disque (`storage/`). | **P1** | 2 jours |
| **7. Tests (Backend & E2E)** | 109 tests `pytest` verts (unitaires, RBAC, collecteur avec fixtures, imports). | Tests E2E Playwright (`frontend/tests/`) encore calés sur l'ancien template (pas de parcours E2E `/tenders`, `/collector`, `/imports`, RBAC UI) ; `biome` perturbé par un `biome.json` parent hors repo. | **P1** | 2–3 jours |
| **8. CI/CD** | Workflows `.github/workflows/` issus du template. | Workflows CI/CD non encore audités/adaptés pour valider systématiquement `ruff`, `mypy`, `ty`, `pytest`, `tsc`, `vite build`, et `alembic upgrade head` sur base vierge à chaque PR. | **P1** | 1 jour |
| **9. Workflow commercial** | Statuts `TenderStatus` (`new` → `qualified` / `closed`), `technical_notes`, historique `TenderUpdate`. | Pas d'assignation d'un tender à un responsable commercial/technique (`assigned_to_user_id`), pas de décision Go/No-Go formalisée avec motif, ni de suivi de préparation de dossier. | **P1** | 2–3 jours |
| **10. Scoring de pertinence (`ai/`)** | Classification déterministe par mots-clés (7 catégories FR/EN/AR) ; `backend/app/ai/__init__.py` vide. | Pas de score de pertinence (`0–100`) basé sur l'historique ENERP, la localisation, le budget ou l'analyse sémantique LLM des objets/descriptions. | **P2** | 4–6 jours |
| **11. Extraction documentaire** | Upload/téléchargement/SHA-256 de PDF par appel d'offres. | Pas d'extraction automatique de texte PDF (`pypdf`/`pdfplumber`/OCR) pour détecter critères d'éligibilité, cautions, délais et lots dans les cahiers des charges. | **P2** | 4–5 jours |
| **12. UX & Modules masqués** | 5 pages `ModulePlaceholder` masquées de la sidebar (`/ai-analysis`, `/documents`, `/opportunities`, `/notifications`, `/reports`). | Implémenter progressivement ces vues (vue transverse des documents, centre de notifications, exports rapports PDF/Excel depuis le dashboard) ou supprimer les routes si abandonnées. | **P2** | 3–5 jours |
| **13. Documentation** | `README.md`, `.env.example`, `docs/tuneps_access_study.md` à jour ; `CLEANUP_AUDIT.md` créé. | Manque un guide utilisateur métier (pour les commerciaux/techniques ENERP) et un runbook d'exploitation (procédure backup/restore, rotation des logs, gestion incident TUNEPS). | **P2** | 1–2 jours |

---

## Feuille de route recommandée

1. **Sprint 1 (P0 — Mise en production sûre, ~4 jours)** :
   * Monter un volume persistant pour `backend/storage/` dans `compose.yml` et ajouter `restart: unless-stopped`.
   * Mettre en place le script/cron de backup quotidien (`pg_dump` + archive `storage/`) et tester une restauration complète.
   * Durcir la validation des secrets au démarrage hors `development` et ajouter un rate-limiting sur `/login/access-token`.
2. **Sprint 2 (P1 — Veille autonome & fiabilité, ~8 jours)** :
   * Implémenter `scheduler/` (collecte TUNEPS périodique + alertes d'échéances Email/Telegram).
   * Ajouter l'assignation utilisateur et la décision Go/No-Go sur `Tender`.
   * Ajouter les tests E2E Playwright sur les parcours critiques ENERP et nettoyer les workflows GitHub Actions.
3. **Sprint 3 (P2 — Intelligence & Productivité, ~10 jours)** :
   * Extraction de texte PDF sur `TenderDocument` + scoring de pertinence dans `ai/`.
   * Réactiver les vues transverses (`/documents`, `/notifications`, `/reports`) au fur et à mesure de leur implémentation réelle.
