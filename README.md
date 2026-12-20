# Pitchside

Pitchside est un site de football (HTML/CSS/JS) associé à une API FastAPI. Les données de matchs et de classements proviennent de **football-data.org v4** (`https://api.football-data.org/v4` par défaut).

## Fonctionnalités

- **Scores et rencontres** : matchs du jour ou sur une période, mode direct, filtrage par compétition et par favoris.
- **Classements** : classements des grands championnats, chargés progressivement dans le frontend.
- **Actualités** : articles statiques lus depuis `articles.json`.
- **Comptes** : inscription et connexion par e-mail et mot de passe, session JWT (HS256, valable 7 jours).
- **Favoris** : équipes et compétitions enregistrées sur l'appareil (stockage local du navigateur), synchronisées avec le compte lorsque l'utilisateur est connecté.
- **Langues** : français, anglais et arabe, avec passage en RTL (`dir="rtl"`) pour l'arabe.
- **Confidentialité** : page `privacy.html` disponible en français, anglais et arabe.

## Fichiers principaux

- `main.py` : application FastAPI, routes football, cache mémoire, métriques et intégration football-data.org v4.
- `auth.py` : inscription, connexion, JWT, hachage Argon2 et limitation des tentatives.
- `db.py` : modèles et accès base de données via SQLAlchemy (`User`, `UserFavorite`).
- `favorites.py` : routes de favoris par compte.
- `MIGRATIONS.md` : migrations de base de données avec Alembic (`alembic upgrade head`, `alembic stamp 0001_baseline`).
- `index.html`, `js/app.js`, `css/` : interface du site.
- `privacy.html` : politique de confidentialité trilingue.
- `articles.json` : actualités affichées par le frontend.
- `opencode.json` : configuration des agents OpenCode du projet.
- `Tests/` : tests pytest (`test_auth.py`, `test_favorites.py`, `test_lifecycle.py`, `test_metrics.py`).
- `requirements.txt`, `requirements-dev.txt`, `pytest.ini` : dépendances et configuration des tests.

## Variables d'environnement

| Variable | Rôle |
| --- | --- |
| `FOOTBALL_DATA_API_KEY` | Clé de l'API football-data.org v4, envoyée au fournisseur via l'en-tête `X-Auth-Token`. Obligatoire au démarrage hors `test` et `development`. |
| `APP_ENV` | Environnement : `production` (défaut), `development` ou `test`. |
| `JWT_SECRET` | Secret de signature des jetons JWT (HS256). Obligatoire hors `test` et `development`, avec au moins 32 caractères. En `test`/`development`, un secret éphémère est généré si la variable est absente. |
| `DATABASE_URL` | URL SQLAlchemy de la base. Obligatoire hors `development`/`test` (PostgreSQL en production ; les préfixes `postgres://` et `postgresql://` sont convertis en `postgresql+psycopg://`). En `development`/`test`, vaut `sqlite:///./dev.db` par défaut. |
| `CORS_ORIGINS` | Origines autorisées, séparées par des virgules. Par défaut : l'origine GitHub Pages du projet et deux origines locales (`localhost:5500`, `127.0.0.1:5500`). |
| `METRICS_TOKEN` | Jeton optionnel attendu dans l'en-tête `X-Metrics-Token` pour `GET /metrics`. S'il est absent ou vide, `/metrics` répond `404`. |

Autres variables lues dans `main.py` :

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `API_BASE_URL` | `https://api.football-data.org/v4` | URL de base du fournisseur. |
| `REQUEST_TIMEOUT` | `12` | Timeout HTTP en secondes. |
| `API_MIN_INTERVAL` | `7.0` | Intervalle minimum en secondes entre deux appels sortants au fournisseur. |
| `CACHE_TTL_FIXTURES` | `60` | Durée de vie du cache des matchs (secondes, minimum 5). |
| `CACHE_TTL_STANDINGS` | `21600` | Durée de vie du cache des classements (secondes, minimum 60). |
| `CACHE_PURGE_INTERVAL` | `300` | Intervalle de purge du cache (secondes, minimum 30). |
| `CACHE_STALE_TTL` | `3600` | Fenêtre maximale de secours du cache après expiration (secondes). |
| `PURGE_MAX_CONSECUTIVE_FAILURES` (ou `PURGE_MAX_FAILURES`) | `3` | Nombre d'échecs consécutifs avant l'arrêt de la tâche de purge (minimum 1). |
| `BACKGROUND_STOP_TIMEOUT` | `5` | Délai maximal d'arrêt de la tâche de fond (secondes, minimum 1). |
| `LOG_LEVEL` | `INFO` | Niveau de journalisation. |

Le plan gratuit de football-data.org limite le nombre de requêtes par minute ; `API_MIN_INTERVAL` espace les appels sortants pour respecter cette limite. Les saisons accessibles dépendent du plan souscrit.

## Lancement local (Windows PowerShell)

Depuis le dossier du projet, définir les variables dans la même fenêtre PowerShell que la commande de lancement :

```powershell
python -m pip install -r requirements.txt
$env:APP_ENV = "development"
$env:JWT_SECRET = "<chaine-aleatoire-de-32-caracteres-minimum>"
$env:FOOTBALL_DATA_API_KEY = "<votre-cle-football-data>"
python -m uvicorn main:app --port 8000
```

En `development`, la base SQLite par défaut est `dev.db` si `DATABASE_URL` n'est pas définie. La clé `FOOTBALL_DATA_API_KEY` n'est pas exigée au démarrage dans cet environnement, mais elle reste nécessaire pour interroger réellement le fournisseur. Le frontend ouvert sur `localhost` ou `127.0.0.1` appelle `http://localhost:8000`.

## Déploiement

- **API (Railway)** : mise à jour du service avec la commande `railway up` depuis le dossier du projet, avec les variables d'environnement configurées dans Railway (dont `FOOTBALL_DATA_API_KEY`).
- **Site statique (GitHub Pages)** : publication après un `git push`.

## Routes

- `GET /` : informations de base sur l'API.
- `GET /health` : état du service, fournisseur et nombre d'entrées en cache.
- `GET /docs` : documentation interactive FastAPI.
- `GET /api/competitions` : liste des compétitions configurables. Les ID de compétitions sont définis dans le dictionnaire `COMPETITIONS` de `main.py`.
- `GET /api/scores` : rencontres (`lang=fr|en|ar`, `from`, `to`, `live=true`, `league`, `season`). La période ne peut pas dépasser 7 jours.
- `GET /api/standings/{comp}` : classement d'une compétition (`season` optionnel, année UTC par défaut).
- `GET /api/fixtures/{fixture_id}` : détail d'un match (`lang=fr|en|ar`).
- `GET /api/provider/status` : diagnostic léger du fournisseur (sans exposer la clé).
- `POST /api/auth/register` : création de compte (e-mail, mot de passe, pseudo facultatif).
- `POST /api/auth/login` : connexion et obtention d'un jeton JWT.
- `GET /api/auth/me` : utilisateur courant (en-tête `Authorization: Bearer <jeton>`).
- `GET /api/favorites` : favoris du compte connecté (jeton requis).
- `PUT /api/favorites` : remplacement des favoris du compte connecté (jeton requis).
- `GET /metrics` : compteurs applicatifs, protégés par l'en-tête `X-Metrics-Token` (répond `404` sans jeton valide ou si `METRICS_TOKEN` n'est pas défini).

## Cache et résilience

- Le cache est en mémoire (`TTLCache`). Après expiration du TTL, une réponse peut être servie si le fournisseur échoue et que la fenêtre `CACHE_STALE_TTL` n'est pas dépassée ; l'en-tête `X-Pitchside-Cache` vaut alors `stale`, sinon `fresh-or-hit`.
- `lang=fr|en|ar` localise le libellé de statut des matchs (`status_label`). Les noms de clubs et de compétitions restent ceux du fournisseur.
- Une tâche de purge périodique supprime les entrées expirées ; les erreurs sont journalisées et la tâche s'arrête après le nombre configuré d'échecs consécutifs.

## Sécurité

- **Aucune clé côté client** : la clé football-data.org reste côté serveur dans `FOOTBALL_DATA_API_KEY` ; le frontend ne contient pas de clé API.
- **Mots de passe hachés avec Argon2** via `argon2-cffi` ; aucun mot de passe n'est stocké en clair.
- **Limitation des tentatives de connexion** en mémoire : 5 échecs par fenêtre de 15 minutes pour un couple IP/e-mail, avec verrou en mémoire. Ce compteur est propre à chaque instance et se réinitialise au redémarrage.
- **Cache en mémoire** propre à chaque instance, vidé au redémarrage.
- **Jetons et validation** : JWT signés en HS256 avec expiration de 7 jours ; configuration JWT vérifiée au démarrage hors `test`/`development`.
- **Métriques protégées** : `GET /metrics` compare `X-Metrics-Token` à `METRICS_TOKEN` en temps constant et masque la route (`404`) si aucun jeton n'est configuré ou fourni.
- **CORS restreint** aux origines de `CORS_ORIGINS`, méthodes `GET`, `POST`, `PUT`.

## Tests

Installer les dépendances de développement puis lancer pytest depuis la racine du projet :

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q .
```

Le dossier `Tests/` contient `test_auth.py`, `test_favorites.py`, `test_lifecycle.py` et `test_metrics.py`. `pytest.ini` active le mode asyncio automatique.
