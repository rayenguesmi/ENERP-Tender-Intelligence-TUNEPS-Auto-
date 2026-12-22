# ENERP Tender Intelligence (TUNEPS Auto)

Outil interne de veille, classification et suivi des appels d'offres publics tunisiens pour **ENERP**.
Le dépôt officiel et la signature des offres restent strictement humains : aucune soumission automatique.

## Fonctionnalités principales

* **Collecte TUNEPS autorisée & incrémentale** : appels d'offres (`bid/master`) et consultations (`vSpShopMaster`) via `httpx`, avec reprise par *watermark* (`publicDt`), respect du débit (`COLLECTOR_RATE_LIMIT_SECONDS >= 2.0`), certificat TLS intermédiaire dédié, et suivi en temps réel.
* **Normalisation, déduplication & historique immuable** : empreinte `dedup_fingerprint`, unicité `(source_name, notice_type, source_reference)` et journalisation complète des modifications (`TenderUpdate`).
* **Classification multi-catégories ENERP** : 7 catégories métier (FR / EN / AR) par règles et mots-clés, avec préservation des affectations manuelles.
* **Gestion des appels d'offres** : cycle de vie complet (`new`, `under_review`, `qualified`, `active`, `amended`, `closed`, `cancelled`, `expired`), notes techniques et pièces jointes PDF (stockage local + SHA-256).
* **Profils de recherche & Import CSV/XLSX** : veille ciblée multilingue, téléchargement de modèles `.csv`/`.xlsx` et import avec prévisualisation (`dry_run`).
* **Tableau de bord** : KPIs, répartition par catégorie et par acheteur public, état de la dernière synchronisation.
* **Sécurité & RBAC** : authentification JWT, 5 rôles (`administrator`, `commercial_manager`, `technical_manager`, `management`, `read_only`), audit log, inscription publique désactivée (création par administrateur uniquement).

## Stack technique

* **Backend** : FastAPI, SQLModel / SQLAlchemy, Alembic, PostgreSQL 18, `httpx`, `openpyxl`.
* **Frontend** : React 19, TypeScript, Vite, TanStack Router & Query, Tailwind CSS, shadcn/ui, i18n FR/EN/AR (LTR/RTL).
* **Infra** : Docker Compose, Traefik v3.

## Démarrage rapide (développement)

1. Copier `.env.example` vers `.env` et renseigner `SECRET_KEY`, `POSTGRES_PASSWORD`, `FIRST_SUPERUSER_PASSWORD`.
2. Démarrer la base de données et Mailpit :
   ```bash
   docker compose up -d db mailpit
   ```
3. Backend :
   ```bash
   cd backend
   alembic upgrade head
   python -m app.initial_data
   fastapi dev
   ```
4. Frontend :
   ```bash
   cd frontend
   npm run dev
   ```

## Tests & Qualité

* **Backend** : `ruff check`, `mypy app`, `pytest -v` (depuis `backend/`).
* **Frontend** : `tsc -p tsconfig.build.json --noEmit`, `npm run build` (depuis `frontend/`).

## Documentation

* [Backend](./backend/README.md) · [Frontend](./frontend/README.md) · [Développement](./development.md) · [Déploiement Docker Compose](./deployment-docker-compose.md)
* [Étude d'accès TUNEPS](./docs/tuneps_access_study.md)
