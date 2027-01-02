# Architecture Pitchside

Ce document fixe les conventions durables du schéma et le contrat du socle
d'import extensible (ticket DB-06). Il ne remplace pas `MIGRATIONS.md`.

## 1. Conventions pour toute nouvelle table

Toute nouvelle table ajoutée à `db.Base` doit respecter les règles suivantes.
Les écarts existants sont listés explicitement dans `NON_CONFORMING_TABLES`
(voir section 1.1) ; aucune nouvelle exception ne doit être ajoutée sans
décision explicite de l'Architecte.

1. **Identifiant interne** : clé primaire entière `id` auto-incrémentée,
   jamais un identifiant fournisseur.
2. **Données métier** : colonnes `source` (String 50, nullable), `extra` (JSON,
   nullable, défaut `{}` côté applicatif), `locked_fields` (JSON, nullable,
   défaut `[]`), `created_at` et `last_updated` (DateTime timezone=True,
   non nullable, défauts UTC gérés par SQLAlchemy).
3. **Identifiants externes** : jamais dans la table métier. Ils vivent dans une
   table dédiée `<entité>_external_ids` avec `id`, la clé étrangère vers
   l'entité interne, `provider` et `provider_id`, deux contraintes uniques
   nommées (`provider, provider_id` et `entité_id, provider`) et une clé
   étrangère `ON DELETE CASCADE`.
4. **Contraintes et index nommés** : toute contrainte unique, check, clé
   étrangère ou index porteur d'une règle métier a un nom explicite préfixé
   `uq_`, `ck_`, `ix_`, `fk_` selon le cas. Les noms sont stables et uniques.
5. **Migrations** : une évolution de schéma = une nouvelle migration Alembic.
   Les révisions `0001_baseline`, `0002_clubs_players`,
   `0003_clubs_flexible` et `0004_matches` sont figées et ne doivent plus être
   modifiées. Le downgrade d'une migration est refusé si la table concernée
   contient des données (la migration lève une erreur explicite avant toute
   suppression).
6. **Aucune colonne liée aux paris** : aucun nom de table ou de colonne ne peut
   contenir `bet`, `odds`, `cote`, `bookmaker`, `wager`, `stake` ou `pari`
   (insensible à la casse et aux accents, motif de contrôle
   `(?i)(bet|odds|cote|bookmaker|wager|stake|pari)`).
7. **Aucune suppression de données importées** : les imports créent ou mettent
   à jour, ils ne suppriment jamais de ligne métier.
8. **Valeurs absentes** : une valeur absente ou `null` dans une source n'efface
   jamais une valeur existante. Les champs listés dans `locked_fields` sont
   conservés tels quels face à toute source.

### 1.1 Exception explicite : tables actuelles non conformes

Liste fermée, vérifiée par un test de conventions :

- `users`, `user_favorites` : tables applicatives antérieures aux conventions
  (`user_favorites` n'a pas `source`/`extra`/`locked_fields`/`last_updated`).
- `club_competitions` : table de liaison sans colonnes de métadonnées.
- `club_external_ids`, `player_external_ids`, `match_external_ids` : tables
  dédiées aux identifiants externes (convention 3), sans les colonnes
  `source`/`extra`/`locked_fields`/`created_at`/`last_updated`.
- `import_runs` : table d'audit des imports, sans les colonnes de données
  métier (`source` est remplacé par `provider`).

Toute autre table de `db.Base` doit satisfaire les conventions 1, 2, 4 et 6.

## 2. Socle d'import extensible (DB-06)

### 2.1 Séparation des responsabilités

- `importers/core.py` : **aucune connaissance d'une source particulière**.
  Il porte la validation de `DATABASE_URL` et du contrôle d'hôte (mêmes règles
  que l'ancien importateur football-data.co.uk, `--allow-host` compris), la
  création du moteur d'import, le contrôle du schéma, la simulation par défaut,
  la transaction par fichier, le respect de `locked_fields`, l'écriture dans
  `import_runs`, le rapport et les fonctions de synchronisation par type
  d'entité (`sync_competitions`, `sync_seasons`, `sync_clubs`, `sync_matches`).
  Ajouter une nouvelle fonction de synchronisation d'entité ne doit pas
  modifier les fonctions existantes.
- `importers/openfootball.py` : **lecture et conversion seulement**. Il lit les
  JSON locaux openfootball, le référentiel `openfootball_clubs.csv` en lecture
  seule, convertit dates/heures/scores/statuts/clubs en données normalisées et
  délègue toute écriture à `core`.
- `import_openfootball.py` : CLI mince.
- L'ancien importeur (`importers/football_data_uk.py`, `import_matches.py`)
  n'est ni importé ni modifié.

### 2.2 Preloading des références

Pour chaque fichier traité, le socle précharge en une passe les références
nécessaires (compétition, saison, clubs et identifiants externes de clubs,
identifiants externes de matchs, matchs existants de la saison, associations
club-compétition). Les boucles par match ne font aucune requête répétée pour
retrouver clubs, saison ou identifiants : elles consultent et mettent à jour
un cache mémoire de références.

### 2.3 Source openfootball

- `PROVIDER = SOURCE = "openfootball"`.
- Championnat déduit du nom du fichier JSON :
  `en.1` → `PL` (`Europe/London`), `es.1` → `PD` (`Europe/Madrid`),
  `de.1` → `BL1` (`Europe/Berlin`), `it.1` → `SA` (`Europe/Rome`),
  `fr.1` → `FL1` (`Europe/Paris`).
- Saison `2025` : `start_year=2025`, label `"2025/2026"`, clé d'identifiant
  externe `"2025-2026"`.
- Date et heure locales converties dans le fuseau du championnat :
  `kickoff_utc` en UTC ; `match_date` = date UTC du coup d'envoi. Sans heure :
  `kickoff_utc = None` et `match_date` = date locale fournie.
- `"Matchday N"` → `matchday = N`.
- `score` : objet `{"ft": [h, a], "ht": [h, a]}` (paires d'entiers ≥ 0, `ht`
  optionnel). Une liste nue `[0, 0]` vaut `ft = 0-0`, `ht = None` ; toute autre
  liste nue est rejetée. Un score non valide rejette la ligne.
- `status` : `"canceled"` → statut stocké `"CANCELLED"`, scores `None` (même si
  un score est présent). Sinon, la présence d'un score → `"FINISHED"`. Tout
  autre cas (ni annulé ni score) est rejeté.
- Identifiant externe de match (`match_external_ids`, provider `openfootball`) :
  `"<ligue>:<saison>:<home>:<away>"`, ex. `fr.1:2025-2026:home:away`, avec les
  noms d'équipes tels que fournis par openfootball et `saison` au format
  `2025-2026`.
- Le fichier `import_runs.report` contient au minimum `source_commit`,
  `commit` et `sha256` (SHA-256 du fichier JSON), ainsi que le rapport complet.
- `importers/openfootball_clubs.csv` est un référentiel en lecture seule
  (`league,source_name,club_name,country` ; alias d'en-tête acceptés
  `openfootball_name`/`name` pour la clé openfootball), 96 lignes uniques. Un
  club est résolu dans cet ordre : identifiant externe `openfootball` déjà
  connu ; sinon ligne exacte du CSV par nom openfootball (`source_name`)
  (réutilisation d'un club existant avec le même `club_name` + `country`, sinon
  création) ; sinon rejet de la ligne « club inconnu ». Jamais de création
  automatique hors fichier.

### 2.4 Intégrité et transactions

- Simulation par défaut : aucune écriture, y compris `import_runs` (rollback
  systématique de la transaction de travail).
- Avec `--apply` : une transaction par fichier. Un seul rejet (conversion,
  club inconnu, conflit de date, etc.) annule tout le fichier ; seul un
  `ImportRun` au statut `failed` est enregistré dans une transaction séparée.
  En cas de succès, les données et l'`ImportRun` `completed` sont validés
  ensemble.
- Réimport : mise à jour sans doublon ; un champ absent (`None`) n'efface rien ;
  les `locked_fields` sont conservés ; aucune suppression.
- Match existant d'une autre source (même saison, mêmes clubs) :
  - même date → rattachement : ajout de l'identifiant externe openfootball,
    aucun champ existant n'est écrasé (ni complété), les écarts sont signalés
    dans `report.discrepancies` / les avertissements ;
  - autre date → rejet de la ligne « date différente du match existant ».
- Rapport : `file`, `provider`, `source`, `source_commit`, `commit`, `sha256`,
  `rows_read`, `rows_accepted`, `rows_rejected`, `created`, `updated`,
  `unchanged`, `attached`, `rejected`, `warnings`, `discrepancies`, `status`,
  `error` éventuel.

### 2.5 Contrat public minimal

`importers/core.py` expose au minimum :
`ImporterError`, `validate_database_url`, `describe_database_target`,
`run_import`, les dataclasses normalisées (`NormalizedFile`, `MatchInput`,
`ClubInput`, `CompetitionInput`, `SeasonInput`), un cache de références et les
fonctions `sync_competitions`, `sync_seasons`, `sync_clubs`, `sync_matches`.

`importers/openfootball.py` expose au minimum :
`PROVIDER`, `LEAGUES`, `DEFAULT_CLUBS_PATH`, `load_clubs`,
`convert_file(path, *, season, clubs=None) -> NormalizedFile`, et
`run_import(*, season, files, source_commit, apply=False, allow_host=None,
database_url=None, clubs_path=None, out=None, err=None) -> int`.

`import_openfootball.py` accepte exactement :
`python import_openfootball.py --season 2025 --source-commit <hash>
--file <json> [...] [--apply] [--allow-host <hôte>]`
et retourne 0 si tous les fichiers réussissent, 1 sinon.
