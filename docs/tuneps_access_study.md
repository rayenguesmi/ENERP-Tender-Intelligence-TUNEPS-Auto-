# Étude d'accessibilité et de conformité — TUNEPS (`www.tuneps.tn`)

**Statut du document** : Reconnaissance technique effectuée le **2026-12-10** (mise à jour consultations le **2026-12-18**).  
**Portée actuelle** : Le connecteur TUNEPS (appels d'offres + consultations) est **implémenté et testé** dans `backend/app/collectors/tuneps/` (`client.py`, `collector.py`, `normalizer.py`, `schemas.py`, certificat `certs/tuneps_intermediate.pem`), conformément aux contraintes de cette étude.  
**Règle de rédaction** : Tout constat observé directement lors des tests du **2026-12-10** / **2026-12-18** est marqué **VÉRIFIÉ** ; tout point non encore confirmé reste marqué **À VÉRIFIER** avec sa méthode de vérification.

---

## 1. Objectif

Permettre à **ENERP Tender Intelligence** de collecter de manière fiable, traçable et strictement conforme les avis d'appels d'offres publics auxquels **ENERP** est autorisée à accéder sur la plateforme tunisienne des marchés publics en ligne (**TUNEPS**), afin d'alimenter le référentiel interne (`Tender`, `TenderDocument`, `CollectionRun`) sans action automatisée interdite.

---

## 2. Constats techniques de la reconnaissance (VÉRIFIÉ le 2026-12-10)

### 2.1. `robots.txt` et page d'accueil
- **`https://www.tuneps.tn/robots.txt`** — **VÉRIFIÉ le 2026-12-10** : retourne **HTTP 404 Not Found** (`X-Powered-By: Express`, corps `Cannot GET /robots.txt`). Aucune directive `Disallow` / `Crawl-delay` n'est publiée à cette URL.
- **`https://www.tuneps.tn/` et `/portail/offres`** — **VÉRIFIÉ le 2026-12-10** : retourne **HTTP 200 OK** (`content-length: 1278`). Il s'agit d'une **Single-Page Application (SPA) Angular** (`<title>TUNEPS-3</title>`, `<app-root>` avec spinner de chargement, scripts `runtime.js`, `polyfills.js`, `main.js`). **Aucun contenu d'annonce n'est présent dans le HTML initial**.
- **Chaîne TLS** — **VÉRIFIÉ le 2026-12-10** : `httpx` (via `certifi` sous Python 3.14) échoue avec `[SSL: CERTIFICATE_VERIFY_FAILED] unable to get local issuer certificate`, ce qui indique une chaîne de certificats intermédiaires incomplète servie par `www.tuneps.tn` (Windows Schannel / `curl.exe` le résout via AIA). Le futur client devra charger le certificat intermédiaire manquant dans le trust store (sans jamais utiliser `verify=False`).

### 2.2. Accès public à la liste et au détail des annonces (XHR / API JSON)
- **Accessibilité sans connexion** — **VÉRIFIÉ le 2026-12-10** :
  - `POST https://www.tuneps.tn/api2/portail/bid/master/data` (avec `SearchObject` JSON `{"pagination": {"offSet": 0, "limit": 5}, "listSort": [...], "dataSearch": [], "listCol": []}`) retourne **HTTP 200 OK** en JSON **sans authentification, sans redirection vers login, et sans CAPTCHA**.
  - Total observé : **`65 699` avis** (`payload.total`).
  - `GET https://www.tuneps.tn/api2/portail/bid/master/{epBidMasterId}` retourne **HTTP 200 OK** avec la fiche détaillée complète en JSON.
  - Note : `ng-recaptcha` (`app-recaptcha`) est présent dans le bundle Angular pour d'autres écrans (ex. formulaires/authentification), mais **n'est pas exigé** sur `/api2/portail/bid/master/data` ni sur `/api2/portail/bid/master/{id}`.
- **Pagination, tri et filtres** — **VÉRIFIÉ le 2026-12-10 / mis à jour le 2026-12-14** :
  - Pagination native via `pagination.offSet` (index de page 0-based) et `pagination.limit`.
  - Tri natif : le champ **`sort`** (objet singulier `{"nameCol": "publicDt", "direction": "desc nulls last"}`) trie effectivement par date de publication décroissante (**VÉRIFIÉ le 2026-12-14**), alors que `listSort` (tableau) est ignoré par l'endpoint.
  - Présence d'un endpoint `GET /api2/portail/bid/master/report` dans le service Angular ; pas d'export CSV/XLSX direct observé sur `OffersTableComponent` (**À VÉRIFIER** visuellement dans l'UI Angular).

### 2.3. Filtres `dataSearch` et champs de statut observés (**VÉRIFIÉ le 2026-12-14**)
Observations issues de `FilterAppelOfferComponent` dans le bundle Angular (`main.js`) et de tests en lecture seule sur `POST /api2/portail/bid/master/data` (format `{"key": ..., "value": ..., "specificSearch": ...}`) :

| Critère | Clé / Opérateur `dataSearch` | Statut |
| :--- | :--- | :--- |
| Avis publiés uniquement | `{"key": "publicYn", "value": "Y", "specificSearch": "="}` | **VÉRIFIÉ le 2026-12-14** (`total` passe de `65 710` à `62 649`) |
| Mots-clés (titre FR) | `{"key": "bidNmFr", "value": "<mot>", "specificSearch": "upper_like"}` | **VÉRIFIÉ le 2026-12-14** (`SOLAIRE` → `total = 56`, ANME) |
| Mots-clés (titre AR / EN) | `bidNmAr` (`upper_like`) présent dans `FilterAppelOfferComponent` ; `bidNmEn` non utilisé | **À VÉRIFIER** (filtrer AR/EN côté application par sécurité) |
| Date de publication (`>=` / `<=`) | `{"key": "publicDt", "value": "YYYY-MM-DD", "specificSearch": ">=" / "<="}` | **VÉRIFIÉ le 2026-12-14** (`>= 2026-12-01` → `total = 409`) |
| Date limite de remise (`>=`) | `{"key": "bdRecvEndDt", "value": "YYYY-MM-DD", "specificSearch": ">="}` | **VÉRIFIÉ le 2026-12-14** (`>= 2026-12-14` → `total = 974`) |
| Acheteur public | `bidInstNm` (`upper_like`) | **À VÉRIFIER** (`"STEG"` → `total = 0` ; filtrer côté application) |
| Lieu d'exécution | `executionPlaceStrFr` (`upper_like`) | **NON pris en charge côté API** (`total = 62 649` inchangé, **VÉRIFIÉ le 2026-12-14**) → filtrer côté application |
| Catégorie / Type de marché | `bizKind`, `pbkStrId` (`equals` sur codes numériques internes dans `main.js`) | **À VÉRIFIER** (filtrer par catégorie ENERP côté application) |
| Statut d'annulation / infructuosité | Seul `publicYn` (`"Y"`) / `publicYnStrFr` (`"Affiché"`) est observé dans `GET /bid/master/{id}` | **À VÉRIFIER** — aucun champ d'annulation explicite confirmé dans les réponses réelles |

### 2.4. Consultations (`vSpShopMaster`, **VÉRIFIÉ le 2026-12-18**)
- **Endpoints publics sans connexion ni CAPTCHA** (**VÉRIFIÉ le 2026-12-18**) :
  - Liste : `POST /api2/portail/vSpShopMaster/data` (total observé : **`264 937` consultations** avec `publicYn = "Y"`).
  - Détail : `GET /api2/portail/vSpShopMaster/{spShopMasterId}`.
  - Lien public : `https://www.tuneps.tn/portail/consultations/consultationdetails/{spShopMasterId}/{shopNo}`.
- **Tri & filtres `dataSearch` confirmés** (**VÉRIFIÉ le 2026-12-18**) :
  - Tri `sort: {"nameCol": "publicDt", "direction": "desc nulls last"}` fonctionnel.
  - `publicYn = "=" "Y"`, `shopNmFr` (`upper_like`), `publicDt >= "YYYY-MM-DD"`, `spRecvEndDt >= "YYYY-MM-DD"` acceptés.
- **Champs observés dans `vSpShopMaster/{id}`** : `spShopMasterId` (ID), `shopNo` (référence), `shopNmFr`/`shopNmAr`/`shopNmEn` (objet), `instNm` (acheteur), `publicDt` (date de publication), `spRecvEndDt` (date limite de remise des offres, exploitable pour définir « non expirée »), `publicYn` (`"Y"`). Aucun champ d'annulation explicite confirmé (**non détecté**).
- **Fixtures anonymisées** : 5 fiches + 1 échantillon de liste sauvegardés dans [backend/tests/fixtures/tuneps/consultations/](file:///c:/Users/Lenovo/Desktop/appel%20d%20offre%20automatique/full-stack-fastapi-template/backend/tests/fixtures/tuneps/consultations).

---

## 3. Évaluation des méthodes d'accès

| Méthode | Disponibilité | Authentification & CAPTCHA | Limites de débit | Risques & Conformité |
| :--- | :--- | :--- | :--- | :--- |
| **API JSON publique du portail (`api2/portail`)** | **VÉRIFIÉ le 2026-12-10** (endpoints `POST /api2/portail/bid/master/data` et `GET /api2/portail/bid/master/{id}` accessibles en 200 OK) | Aucune authentification ni CAPTCHA requis sur ces endpoints publics (**VÉRIFIÉ le 2026-12-10**) | **À VÉRIFIER** (aucun `robots.txt` ni header `RateLimit` observé ; appliquer `COLLECTOR_RATE_LIMIT_SECONDS >= 2.0`) | **À VÉRIFIER** : confirmer les CGU de TUNEPS sur la lecture automatisée des endpoints publics. Risque modéré de changement de contrat JSON lors d'une mise à jour TUNEPS-3. |
| **Flux RSS/Atom ou Open Data (`data.gov.tn`)** | **À VÉRIFIER** — Consulter `data.gov.tn` | Aucune (public) | **À VÉRIFIER** | Faible risque si disponible officiellement. |
| **Accès authentifié (compte ENERP)** | **À VÉRIFIER** — Tester manuellement avec le compte fournisseur ENERP | **À VÉRIFIER** (login + éventuel `app-recaptcha` / certificat TunTrust) | **À VÉRIFIER** | Risque élevé de blocage du compte commercial ENERP ; à éviter pour la collecte récurrente. |
| **Alertes email officielles** | **À VÉRIFIER** — Vérifier les options d'abonnement dans l'espace fournisseur ENERP | Boîte mail interne ENERP uniquement | Flux passif | Très conforme ; aucun scraping actif. |
| **Import manuel CSV/XLSX** | **VÉRIFIÉ le 2026-12-10** — Déjà implémenté (`POST /api/v1/imports/tenders`) | RBAC interne ENERP | `MAX_IMPORT_ROWS=1000` | Conformité totale. |

---

## 4. Checklist de questions à poser à l'administration TUNEPS (HAICOP / Support)

1. **Conformité d'accès aux endpoints publics `/api2/portail/bid/master/*`** : L'interrogation automatisée en lecture seule (avec User-Agent identifiant ENERP et délai >= 2 s entre requêtes) est-elle autorisée par les CGU ?
2. **Documentation / API officielle** : Existe-t-il une API partenaire ou un export quotidien officiel documenté pour les entreprises inscrites ?
3. **Quotas & fenêtres horaires** : Quelles limites de fréquence et plages horaires recommande TUNEPS ?
4. **Pièces jointes (DAO / TDR)** : Les cahiers des charges associés à un avis sont-ils accessibles publiquement sans session fournisseur ou uniquement après authentification ?
5. **Alertes email officielles** : Quelles options de notification par secteur/CPV sont disponibles pour le compte ENERP ?

---

## 5. Champs récupérables et comparatif avec l'import manuel

Observations issues de `GET /api2/portail/bid/master/{epBidMasterId}` (**VÉRIFIÉ le 2026-12-10**) comparées aux 12 colonnes de l'import manuel :

| Colonne import manuel ENERP | Champ JSON TUNEPS observé | Statut |
| :--- | :--- | :--- |
| `reference_number` | `bidNo` (ex. `20200700414`) et `refNo` | **VÉRIFIÉ le 2026-12-10** |
| `title` | `bidNmFr` / `bidNmAr` / `bidNmEn` | **VÉRIFIÉ le 2026-12-10** |
| `public_buyer` | `bidInstNm` (ex. `Gouvernorat Kasserine`) | **VÉRIFIÉ le 2026-12-10** |
| `description` | Pas de champ description longue distinct dans `bid/master/{id}` (objet dans `bidNm*`, nature dans `pbkStrFr` / `bizKindStrFr`, adresse dans `bdRecvAddrsFr`) | **VÉRIFIÉ le 2026-12-10** |
| `category` | `pbkStrFr` / `bizKindStrFr` (ex. `Fourniture de biens`, `Matériel`) + endpoint `bid/classification/{id}` | **VÉRIFIÉ le 2026-12-10** |
| `publication_date` | `publicDt` (ex. `2020-07-19 10:56:00 000 000`) | **VÉRIFIÉ le 2026-12-10** |
| `submission_deadline` | `bdRecvEndDt` (ex. `2020-08-21 09:00:00.0`) | **VÉRIFIÉ le 2026-12-10** |
| `location` | `executionPlaceStrFr` / `executionPlaceStrAr` (ex. `KASSERINE`) | **VÉRIFIÉ le 2026-12-10** |
| `estimated_budget` | Non présent dans `bid/master/{id}` (seul `biddingDocPrice` = prix du dossier est présent) | **VÉRIFIÉ le 2026-12-10** (`NULL` par défaut) |
| `currency` | `biddingDocPriceCurr` (ex. `TND`) / `internationalBidYnStrFr` | **VÉRIFIÉ le 2026-12-10** |
| `source_reference` | `epBidMasterId` (entier immuable) ou `epBidMasterId:bidModSeq` | **VÉRIFIÉ le 2026-12-10** |
| `source_url` | `https://www.tuneps.tn/portail/offres/details/{epBidMasterId}/{bidNo}` | **VÉRIFIÉ le 2026-12-10** |
| Pièces jointes (`TenderDocument`) | Endpoint `bid/master/report` identifié dans le code ; téléchargement des DAO PDF sans connexion **À VÉRIFIER** (tester l'URL de document avec un `epBidMasterId` récent) | **À VÉRIFIER** |

**Champs non récupérables / protégés** : `technical_notes`, statuts humains (`under_review`, `qualified`), validation d'éligibilité juridique, et données personnelles des agents (`staffNm`, `examChmanIdStr`, `procChmanIdStr` — à ne jamais stocker).

---

## 6. Contraintes fermes de sécurité et de conformité

1. **Aucun contournement** de CAPTCHA, d'authentification ou de limitation de débit (passage automatique du `CollectionRun` à `BLOCKED` en cas de refus).
2. **Aucun secret ni cookie dans les logs** (notamment `cookiesession1` retourné par `Set-Cookie`).
3. **Aucune soumission automatique d'offre** ni signature électronique.
4. **Respect strict du débit** (`COLLECTOR_RATE_LIMIT_SECONDS >= 2.0`) et verrou anti-concurrence (`CollectionRunService.start_run`).

---

## 7. Fixtures anonymisées constituées (VÉRIFIÉ le 2026-12-10)

Sauvegardées dans [backend/tests/fixtures/tuneps/](file:///c:/Users/Lenovo/Desktop/appel%20d%20offre%20automatique/full-stack-fastapi-template/backend/tests/fixtures/tuneps) (sans cookies, sans jetons, et avec anonymisation de `staffNm`, `examChmanIdStr`, `procChmanIdStr`, `regId`, `examChmanId`, `procChmanId`, `encCert`) :
- `portail_offres_shell.html` (squelette SPA Angular)
- `list_page_sample.json` (échantillon de liste `POST /api2/portail/bid/master/data`)
- `tender_detail_1.json` à `tender_detail_5.json` (5 fiches détaillées `GET /api2/portail/bid/master/{id}`)

---

## 8. Recommandation finale — **À CONFIRMER**

> **Choix recommandé : (a) `httpx` + client/normaliseur JSON (sans Playwright)** — **À CONFIRMER** après validation des CGU auprès de TUNEPS.

- **Pourquoi (a) plutôt que (b) Playwright** : Bien que l'interface web soit une SPA Angular, les données publiques des avis sont directement servies en JSON structuré sur `POST /api2/portail/bid/master/data` et `GET /api2/portail/bid/master/{epBidMasterId}`, sans login ni CAPTCHA. `httpx` est donc plus léger, plus rapide, plus fiable et plus respectueux des ressources que Playwright.
- **Point d'attention TLS** : Résoudre proprement la chaîne de certificat intermédiaire de `www.tuneps.tn` dans le trust store du conteneur Python (ne jamais désactiver la vérification TLS).
- **Garde-fou** : Si TUNEPS refuse l'accès automatisé dans ses CGU ou active un blocage/CAPTCHA, basculer sur **(c) rester sur l'import manuel CSV/XLSX** déjà opérationnel + alertes email.
