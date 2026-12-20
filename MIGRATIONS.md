# Migrations de base de données (Alembic)

Les migrations de Pitchside utilisent **Alembic**. Le schéma de référence est
défini par les modèles SQLAlchemy de `db.py` (`Base.metadata`).

## URL utilisée par Alembic

`alembic/env.py` appelle `db.get_migration_database_url()`, qui résout l'URL
dans cet ordre :

1. `MIGRATION_DATABASE_URL` si définie et non vide (après `.strip()`) :
   connexion Neon **directe** (hôte sans `-pooler`), recommandée pour les
   migrations ;
2. sinon `DATABASE_URL` si définie et non vide : repli ;
3. sinon la logique de `db.py` : repli `sqlite:///./dev.db` si `APP_ENV` vaut
   `development` ou `test`, erreur `RuntimeError` sinon.

Les préfixes `postgres://` et `postgresql://` sont convertis en
`postgresql+psycopg://` (comme pour l'application).

L'URL n'est **jamais** écrite dans `alembic.ini` et n'est **jamais**
journalisée. Ne mettez aucune URL réelle dans les fichiers versionnés ;
utilisez des variables d'environnement (voir `.env.example`).

Pour utiliser le repli `DATABASE_URL` à la place de `MIGRATION_DATABASE_URL`,
remplacez le nom de la variable par `DATABASE_URL` dans les exemples ci-dessous
(même syntaxe Unix et PowerShell).

## Déploiement : migrer d'abord, déployer l'API ensuite

Ordre obligatoire pour toute mise en production ou mise à jour du schéma :

1. appliquer les migrations sur la base avec la **chaîne directe Neon**
   (`MIGRATION_DATABASE_URL`, hôte sans `-pooler`) :
   `alembic upgrade head` ;
2. déployer l'API **ensuite**, uniquement si la migration a réussi.

Ce séquencement est nécessaire car le `lifespan` de l'API appelle encore
`db.init_db()` (`create_all`). Déployer l'API avant la migration ferait créer
les tables manquantes hors de la chaîne Alembic et ferait échouer la migration.

Unix :

```bash
MIGRATION_DATABASE_URL='postgresql://<user>:<password>@<endpoint>.<region>.aws.neon.tech/<db>?sslmode=require' \
  alembic upgrade head
# puis seulement après succès : déployer l'API
```

PowerShell :

```powershell
$env:MIGRATION_DATABASE_URL = "postgresql://<user>:<password>@<endpoint>.<region>.aws.neon.tech/<db>?sslmode=require"
alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Migration échouée : ne pas déployer l'API." }
Remove-Item Env:MIGRATION_DATABASE_URL
# puis seulement après succès : déployer l'API
```

## Base neuve

La chaîne complète `0001_baseline` → `0002_clubs_players` crée `users`,
`user_favorites`, `clubs`, `club_competitions` et `players`.

Unix :

```bash
MIGRATION_DATABASE_URL='postgresql://<user>:<password>@<endpoint>.<region>.aws.neon.tech/<db>?sslmode=require' \
  alembic upgrade head
```

PowerShell :

```powershell
$env:MIGRATION_DATABASE_URL = "postgresql://<user>:<password>@<endpoint>.<region>.aws.neon.tech/<db>?sslmode=require"
alembic upgrade head
Remove-Item Env:MIGRATION_DATABASE_URL
```

En local (SQLite en development/test), sans URL :

Unix :

```bash
APP_ENV=development alembic upgrade head
```

PowerShell :

```powershell
$env:APP_ENV = "development"
alembic upgrade head
Remove-Item Env:APP_ENV
```

## Base existante créée par `create_all` / `init_db()`

Si la base existe déjà avec un schéma créé par
`Base.metadata.create_all` / `init_db()`, ne rejouez **jamais** `upgrade` sur
les tables déjà créées.

- Base créée avec les modèles actuels (toutes les tables, dont `clubs`,
  `club_competitions` et `players`) : marquez directement `head`
  (`0002_clubs_players`) comme appliquée.
- Base créée avec le schéma initial uniquement (`users`, `user_favorites`) :
  marquez `0001_baseline`, puis appliquez `alembic upgrade head` pour créer
  `clubs`, `club_competitions` et `players`.

Unix (base créée avec les modèles actuels) :

```bash
MIGRATION_DATABASE_URL='postgresql://<user>:<password>@<endpoint>.<region>.aws.neon.tech/<db>?sslmode=require' \
  alembic stamp head
```

PowerShell (base créée avec les modèles actuels) :

```powershell
$env:MIGRATION_DATABASE_URL = "postgresql://<user>:<password>@<endpoint>.<region>.aws.neon.tech/<db>?sslmode=require"
alembic stamp head
Remove-Item Env:MIGRATION_DATABASE_URL
```

Pour une base limitée au schéma initial, remplacez `head` par
`0001_baseline` dans `stamp`, puis exécutez `alembic upgrade head`.

Avant toute intervention en production : effectuez une sauvegarde de la base,
puis vérifiez l'état (`alembic current`), puis appliquez `stamp` (jamais
`upgrade` sur des tables déjà créées par `create_all`).

## Modifier le schéma

Toute modification de schéma passe désormais par une migration, jamais par
`create_all` :

```bash
alembic revision --autogenerate -m "description du changement"
alembic upgrade head
```

Avant toute migration en production : sauvegardez la base, puis essayez la
migration sur une branche Neon ou une copie de la base.

## Commandes utiles

```bash
# Vérifier la cohérence modèles / base (attendu : No new upgrade operations detected)
alembic check

# Générer une migration à partir des modèles
alembic revision --autogenerate -m "description"

# Appliquer / revenir à la base vide
alembic upgrade head
alembic downgrade base
```

Alembic fonctionne avec SQLite et PostgreSQL. `render_as_batch=True` est
activé automatiquement pour SQLite (nécessaire pour les modifications de
tables), et `compare_type=True` est actif dans les deux modes.

## Démarrage de l'API

Les migrations ne sont **jamais** lancées au démarrage de l'API (`lifespan`,
`init_db()` ou route) : elles restent une étape d'exploitation explicite.

Le `lifespan` appelle toutefois encore `db.init_db()` (`create_all`) : c'est
pourquoi il faut **toujours migrer d'abord** (chaîne directe Neon via
`MIGRATION_DATABASE_URL`, `alembic upgrade head`), **puis déployer l'API**.
Déployer l'API avant la migration ferait créer les nouvelles tables par
`create_all`, hors de la chaîne Alembic, et ferait échouer la migration.
