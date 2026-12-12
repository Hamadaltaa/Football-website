# Pitchside — nouveau backend API-Football

Ce pack est un **nouveau point de départ**. Il ne réutilise pas l'ancien backend Football-Data.org.

## Fichiers
- `main.py` : application FastAPI et intégration API-Football.
- `requirements.txt` : dépendances runtime.
- `requirements-dev.txt` : dépendances de tests.
- `tests/test_lifecycle.py` : tests ciblés sur le cache et l'arrêt des tâches.

## Variables Railway
Créer/vérifier :
- `API_FOOTBALL_KEY` : clé API-Football (ne jamais la mettre dans GitHub).
- `APP_ENV=production`
- `CORS_ORIGINS=https://hamadaltaa.github.io`

Le script utilise le domaine officiel `https://v3.football.api-sports.io` par défaut.
Aucune clé n'est incluse dans le code.

## Lancement local (Windows PowerShell)
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:API_FOOTBALL_KEY="VOTRE_CLE_LOCALEMENT"
$env:APP_ENV="development"
uvicorn main:app --reload
```

## Tests
```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## Routes principales
- `GET /health`
- `GET /docs`
- `GET /api/competitions`
- `GET /api/scores?lang=fr`
- `GET /api/scores?from=2026-12-12&to=2026-12-13`
- `GET /api/scores?live=true`
- `GET /api/standings/PL?season=2026`
- `GET /api/fixtures/{fixture_id}`
- `GET /api/provider/status`
- `GET /metrics`

## Cache de secours et langue
- Après expiration du TTL normal, une réponse valide peut être servie uniquement si API-Football renvoie une erreur et si la fenêtre `CACHE_STALE_TTL` (défaut 3600 secondes) n'est pas dépassée. La réponse porte `X-Pitchside-Cache: stale`; ce comportement ne masque donc pas l'ancienneté.
- `lang=fr|en|ar` localise le libellé de statut des matchs (`status_label`). Les noms officiels des clubs et compétitions restent ceux du fournisseur.

## Cycle de vie et supervision
- `purge_loop` propage `CancelledError`, journalise les erreurs ordinaires, réessaie avec temporisation et s'arrête après `PURGE_MAX_FAILURES` échecs consécutifs.
- Un `add_done_callback` sur `purge_task` journalise toute fin prématurée ou exception.
- `http_client.aclose()` est exécuté via un callback protégé par `asyncio.shield`.
- `app.state.unclosed_resources` vaut `None` en fonctionnement normal. Si le worker résiste à l'annulation, il conserve l'`AsyncExitStack` ouvert; `deferred_cleanup_task` le ferme seulement après la fin effective du worker. Ne pas fermer cet ExitStack manuellement.
- `requirements-dev.txt` installe `pytest` et `pytest-asyncio`; `pytest.ini` active le mode asyncio automatique.

## Notes importantes avant déploiement
1. Le cache est en mémoire : il est propre à chaque instance Railway et se vide lors d'un redémarrage.
2. Le quota API dépend de ton abonnement API-Football. Le délai `API_MIN_INTERVAL` limite le débit mais ne garantit pas un quota journalier suffisant.
3. Les ID de compétitions, notamment Botola Pro et les saisons disponibles, doivent être confirmés dans ton compte API-Football via `/leagues`.
4. Le backend expose un format unifié de scores et de classements, mais le frontend doit être vérifié avec les réponses réelles avant mise en production.
5. `/metrics` est actuellement un endpoint de diagnostic public. Restreins-le ou supprime-le avant une mise en production publique si tu ne souhaites pas exposer les compteurs.
6. La fonction de purge ne touche qu'au cache mémoire; aucun système de base de données n'est supposé.
