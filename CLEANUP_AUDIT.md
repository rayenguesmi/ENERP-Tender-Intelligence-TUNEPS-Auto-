# Rapport d'Audit & Assainissement — ENERP Tender Intelligence

**Branche** : `chore/cleanup-core` (créée depuis `feature/tuneps-consultations` @ `4f388fb`, arbre propre)  
**Portée** : Audit en lecture seule avant toute modification (Étape 1).  
**Outils exécutés** :
- `ruff check --select F401,F841` & `ruff check` (`backend/app`, `backend/tests`)
- `mypy` (`backend/app` — 73 fichiers)
- `ty check` (`backend/app`)
- `tsc -p frontend/tsconfig.json --noEmit` (0 erreur)
- `biome check frontend/src`
- `docker compose -f compose.yml config --services`
- Vérifications ciblées Python/PowerShell (références `Item`, dépendances `package.json`, parité i18n `fr`/`en`/`ar`, RBAC, assets).
*(Note : `vulture` et `knip`/`depcheck` n'étant pas installés dans l'environnement local, leur couverture a été complétée par `ruff F401/F841`, `ARG001`, `tsc`, et une analyse statique des imports/références.)*

---

## A. SUPPRIMER (code mort et restes du template)

| Fichier / Élément | Raison | Preuve | Risque |
| :--- | :--- | :--- | :--- |
| **Module backend `items`** : `backend/app/models/item.py`, `backend/app/api/routes/items.py`, `backend/tests/api/routes/test_items.py`, `backend/tests/utils/item.py`, et références dans `app/api/main.py`, `app/models/__init__.py`, `app/models/user.py`, `app/crud.py` | Exemple CRUD générique issu de `full-stack-fastapi-template`, sans lien avec la veille des appels d'offres ENERP | `Select-String` : `items` n'est utilisé nulle part dans les services métier (`tenders`, `collector`, `dashboard`, `imports`, `search_profiles`). Nécessitera une **nouvelle** migration Alembic (`DROP TABLE item`) sans toucher aux anciennes | **Moyen** — requiert une migration Alembic propre (`alembic heads` = 1) et régénération d'`openapi.json` / client TS |
| **Module frontend `items`** : `frontend/src/routes/_layout/items.tsx`, `frontend/src/components/Items/` (`AddItem.tsx`, `EditItem.tsx`, `DeleteItem.tsx`, `ItemActionsMenu.tsx`, `columns.tsx`), `frontend/src/components/Pending/PendingItems.tsx`, `frontend/tests/items.spec.ts` | Interface et test E2E de l'exemple `items` du template | Non référencé dans `AppSidebar.tsx` (`baseItems` ne contient pas `/items`) ; `PendingItems` n'est importé que par `routes/_layout/items.tsx` | **Faible** — aucune dépendance depuis les écrans ENERP |
| **Assets du template** : `frontend/public/assets/images/fastapi-logo.svg`, `fastapi-logo-light.svg`, `fastapi-icon.svg`, `fastapi-icon-light.svg`, et dossier `img/` (`dashboard-items.png`, `react-email.png`, etc.) | Logos et captures d'écran génériques de `full-stack-fastapi-template` | Recherche dans `frontend/` : `fastapi-logo` = `[]`, `fastapi-icon` = `[]` (remplacés par `Logo.tsx`). `img/` n'est référencé que par le `README.md` du template | **Nul** |
| **Dépendances npm inutilisées** (`frontend/package.json`) : `react-icons`, `form-data`, `@tanstack/router-devtools` | Dépendances non importées dans `frontend/src/` (`@tanstack/react-router-devtools` est utilisé, pas `@tanstack/router-devtools`) | Scan Python des imports dans `frontend/src/` : `react-icons: used=False`, `form-data: used=False`, `@tanstack/router-devtools: used=False` | **Faible** — vérifier `vite build` après suppression |
| **Stub vide** : `frontend/src/services/index.ts` | Fichier ne contenant que `export {}` et jamais importé | `Select-String "services"` dans `frontend/src/` : 0 occurrence | **Nul** |
| **Services Docker de dev superflus en prod** : `adminer` (`compose.yml`) ; `playwright` (`compose.override.yml`) à évaluer selon usage E2E | `adminer` expose une interface SQL web inutile en production ; `playwright` est un service E2E qui n'a pas de tests métier ENERP (`tests/items.spec.ts` obsolète) | `docker compose -f compose.yml config --services` → `db`, `adminer`, `backend`, `proxy`. Aucun test Playwright ne couvre `/tenders` ou `/collector` | **Faible** — garder `mailpit` en `compose.override.yml` pour le dev email ; déplacer ou retirer `adminer` de `compose.yml` |
| **Documentation / scripts du template** : `release-notes.md`, `CONTRIBUTING.md`, `deployment.md` (FastAPI Cloud), `.fastapicloudignore`, `scripts/add_latest_release_date.py`, `scripts/prepare_release.py` | Fichiers de gestion du repo open-source `tiangolo/full-stack-fastapi-template` | Référencent FastAPI Cloud et le cycle de release du template amont, sans rapport avec ENERP | **Nul** |

---

## B. DÉSACTIVER / MASQUER

| Fichier / Élément | Raison | Preuve | Risque |
| :--- | :--- | :--- | :--- |
| **Pages `ModulePlaceholder` dans la navigation** (`AppSidebar.tsx`) : `/ai-analysis` (`AiAnalysisPage.tsx`), `/documents` (`DocumentsPage.tsx`), `/opportunities` (`OpportunitiesPage.tsx`), `/notifications` (`NotificationsPage.tsx`), `/reports` (`ReportsPage.tsx`) | Affichent uniquement `<ModulePlaceholder />` (« module à venir ») ; la gestion des PDF est déjà opérationnelle dans `TenderDetailPage` | `Select-String "ModulePlaceholder"` confirme que ces 5 pages ne contiennent aucune logique métier | **Faible** — masquer les entrées dans `AppSidebar.tsx` (sans casser les routes si besoin, ou en les retirant proprement) améliore l'UX immédiate |
| **Inscription publique** : `POST /api/v1/users/signup` (`backend/app/api/routes/users.py`), route `/signup` (`frontend/src/routes/signup.tsx`), lien dans `login.tsx:139` | Outil **interne** ENERP : les comptes doivent être créés uniquement par un administrateur | `users.py:146` expose `/signup` sans authentification ; `login.tsx:139` affiche un lien « S'inscrire » | **Faible** — désactiver l'endpoint (ou le restreindre/supprimer) et masquer le lien/page `/signup` |
| **Endpoint de test email** : `POST /api/v1/utils/test-email/` (`backend/app/api/routes/utils.py:20`) | Utilitaire de diagnostic non nécessaire en production (ou à restreindre à `FASTAPI_ENV == "development"` comme `private.py`) | `api/main.py:33` conditionne déjà `private.router` à `FASTAPI_ENV == "development"`, contrairement à `utils.py` | **Faible** — aucun appel depuis le frontend |

---

## C. GARDER MAIS CORRIGER

| Fichier / Élément | Raison | Preuve | Risque |
| :--- | :--- | :--- | :--- |
| **Bug filtre `notice_type` dans `_get_live_by_notice_type`** (`backend/app/api/routes/collector.py:457-506`) | Le paramètre `notice_type` est accepté mais **jamais filtré** dans la requête SQLAlchemy → `/collector/consultations/live` retourne aussi les appels d'offres et inversement | `ruff check` : `ARG001 Unused function argument: notice_type` à `collector.py:461` ; absent du `.where(...)` lignes 497-503 | **Élevé (bug fonctionnel)** — corriger en ajoutant `col(Tender.notice_type) == notice_type` |
| **Erreur `mypy` sur `TunepsConsultationListItem.epBidMasterId`** (`backend/app/collectors/tuneps/collector.py:651`) | `mypy` signale une erreur `union-attr` sur `TunepsListItem \| TunepsConsultationListItem` | `mypy backend/app` : `Found 1 error in 1 file (checked 73 source files)` | **Moyen** — ajouter un narrowing/getattr typé pour obtenir 0 erreur `mypy` |
| **Import inutilisé `NoticeType`** (`backend/app/models/__init__.py:23`) | Signalé par `ruff check --select F401` | `F401 app.models.tender.NoticeType imported but unused` (absent de `__all__`) | **Nul** — ajouter `"NoticeType"` à `__all__` |
| **Cohérence RBAC sur `users.py`** (`backend/app/api/routes/users.py`) | `users.py` utilise `get_current_active_superuser` alors que le reste de l'app (et `AppSidebar.tsx:45`) reconnaît `RoleName.ADMINISTRATOR` | `AppSidebar.tsx` vérifie `is_superuser \|\| role.name === "administrator"`, mais `users.py` bloque un admin non-superuser | **Moyen** — aligner avec `require_roles(RoleName.ADMINISTRATOR)` (qui autorise aussi `is_superuser`) |
| **Configuration Biome en double** | `biome check` échoue à cause d'une config racine détectée dans le dossier parent `appel d offre automatique` | `biome check frontend/src` : `Found a nested root configuration, but there's already a root configuration` | **Faible** — vérifier/exécuter Biome avec `--config-path` ou nettoyer hors repo si autorisé |
| **Documentation & `.env.example` obsolètes** : `README.md`, `.env.example`, `docs/tuneps_access_study.md` | `README.md` décrit encore le template générique ; `.env.example` omet `TUNEPS_MAX_REQUESTS_PER_RUN`, `TUNEPS_REFRESH_TRACKED_MAX`, `TUNEPS_WATERMARK_OVERLAP_HOURS`, `TUNEPS_CA_BUNDLE_PATH` ; `tuneps_access_study.md` dit « aucun code de collecte n'a été écrit » alors que `collectors/tuneps/` est complet | Comparaison directe entre `config.py`, `compose.yml`, `.env.example`, `README.md` et `docs/tuneps_access_study.md` | **Nul** |
| **Variables `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`** (`config.py:49-50`, `logging.py:24`) | Présentes dans `Settings` mais aucune implémentation de notification Telegram n'existe encore | `Select-String "TELEGRAM_"` : uniquement `config.py` et `logging.py` | **Nul** — documenter comme réservées Phase 6 (ou conserver masquées) |

---

## D. GARDER tel quel

| Fichier / Élément | Raison | Preuve | Risque |
| :--- | :--- | :--- | :--- |
| **Collecteur TUNEPS & certificat** (`backend/app/collectors/tuneps/*`, `certs/tuneps_intermediate.pem`) | Cœur métier de collecte incrémentale (appels d'offres + consultations, watermark, rate-limit, normalisation) | Tests `backend/tests/collectors/*` + fixtures `backend/tests/fixtures/tuneps/*` | N/A |
| **Modèles & Services métier ENERP** (`tender.py`, `search_profile.py`, `audit.py`, `user.py`, `services/*`, `repositories/*`) | Cœur fonctionnel : statuts, notes techniques, historique immuable, classification 7 catégories FR/EN/AR, import CSV/XLSX, stockage PDF local | Routes `tenders`, `imports`, `search_profiles`, `collection_runs`, `dashboard`, `roles` | N/A |
| **Migrations Alembic existantes** (`backend/app/alembic/versions/*`) | Historique de schéma déjà appliqué en base ; règle stricte : ne jamais modifier | `a1b2c3d4e5f6` → `e5f6a7b8c9d0` | N/A |
| **Frontend métier ENERP** (`features/dashboard`, `features/tenders`, `features/collector`, `features/imports`, `features/settings`, `components/Admin`, `lib/i18n/{fr,en,ar}.ts`, `Logo.tsx`) | Interface opérationnelle complète avec parité i18n 100 % vérifiée (`fr` / `en` / `ar`, RTL/LTR) et `tsc --noEmit` à 0 erreur | `tsc --noEmit` OK ; diff des clés `fr.ts`/`en.ts`/`ar.ts` = `[]` | N/A |
| **Sécurité & Santé** (`core/security.py`, `core/logging.py`, `/utils/health-check/*`, `favicon.png`) | Fondations JWT, masquage des secrets dans les logs, probes Docker/Traefik | `compose.yml` healthcheck utilise `/api/v1/utils/health-check/` | N/A |

---

**Prochaine étape** : En attente de votre validation sur ce rapport (`CLEANUP_AUDIT.md`) avant de passer à l'**Étape 2 (Exécution par commits atomiques)**.
