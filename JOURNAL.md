# JOURNAL.md — Mémoire externe d'exécution (Self-Driven QCM)

> Ce fichier conserve l'historique factuel de chaque jalon exécuté par l'agent autonome.
> Règle (`AGENTS.md`) : consigner chaque ticket terminé (`TXX`) avec les fichiers modifiés, les invariants `INV-*` vérifiés et les résultats des commandes de validation.

---

## État initial du dépôt (Préparation Zero-Touch)

- **Date d'initialisation :** 2026-12-08
- **Sources de vérité :** `docs/SPEC.md` (v2.1), `docs/ROADMAP.md`, `AGENTS.md`, `TASKS.json`
- **Environnement :**
  - Dépôt Git initialisé (`git init`) avec `.gitignore` complet.
  - Projet Python 3.12 (`CPython 3.12.14`) géré via `uv` (`.python-version`, `pyproject.toml`, `uv.lock`, `.venv/`).
  - Dépendances installées : `django`, `qrcode[pil]` ; groupe `dev` : `pytest`, `pytest-django`, `ruff`.
  - Script de vérification : `.openhands/verify.sh` (`uv run ruff check .` puis `uv run pytest -q`).
- **Avancement métier :** `0 / 18` tickets réalisés (aucun code applicatif écrit avant `T01`).

---

## Architecture cible

```text
.
├── config/                  # Projet Django (settings.py avec SQLite WAL, urls.py, wsgi.py)
├── qcm/                     # Application métier unique
│   ├── models.py            # 10 entités canoniques (SPEC.md §3)
│   ├── couleurs.py          # Palette & symboles canoniques (● ▲ ■ ◆)
│   ├── notation.py          # Fonctions pures de calcul des notes
│   ├── resultats.py         # Synthèse des notes et statistiques
│   ├── exports.py           # Export CSV UTF-8 BOM (format INSA)
│   ├── views.py / urls.py   # Vues Professeur, Tableau, Élève et API JSON
│   ├── management/commands/ # import_participants, import_quiz
│   └── tests/               # Oracles automatisés (immutables après validation d'un ticket)
├── templates/qcm/           # Templates Django héritant de base.html (zéro redirection /admin/)
├── static/qcm/              # app.css, prof.css, tableau.css, eleve.css, JS vanilla, fonts/
├── docs/                    # SPEC.md & ROADMAP.md
├── AGENTS.md                # Contrat de gouvernance (< 150 lignes)
├── TASKS.json               # File atomique ordonnée (T01 à T18)
├── JOURNAL.md               # Journal de traçabilité
└── .openhands/verify.sh     # Contrôle qualité automatique
```

---

## Jalons planifiés (`T01` – `T18`)

| Phase | Tickets | Objectif | Statut |
| :--- | :--- | :--- | :--- |
| Phase 1 | `T01` – `T03` | Socle Django/WAL, Modèles canoniques, Couleurs & Notation | `pending` |
| Phase 2 | `T04` – `T06` | Auth Professeur, Groupes/Imports, Banque `QuestionSet` & `Quiz` | `pending` |
| Phase 3 | `T07` – `T09` | Rotation par blocs, Machine à états, Cookie appareil `HttpOnly` | `pending` |
| Phase 4 | `T10` – `T11` | API Polling zéro-fuite, Soumission idempotente & Mode dégradé | `pending` |
| Phase 5 | `T12` – `T15` | Design System, Interfaces Professeur, Tableau 16:9 & Élève Mobile | `pending` |
| Phase 6 | `T16` – `T17` | Résultats, Export CSV INSA & Mode Papier (fusion `APPLI` > `PAPIER`) | `pending` |
| Phase 7 | `T18` | Recette visuelle & E2E adversariaux (Playwright) | `pending` |

---

## Historique des tickets

### T01 — Initialisation Django & Outillage (2026-12-09)

- **Fichiers créés :**
  - `manage.py`
  - `config/__init__.py`, `config/settings.py`, `config/urls.py`, `config/wsgi.py`, `config/db.py`
  - `qcm/__init__.py`, `qcm/apps.py`, `qcm/urls.py`
  - `qcm/tests/__init__.py`, `qcm/tests/test_socle.py`
- **Fichiers modifiés :**
  - `pyproject.toml` : exclusion `ralph_loop.py` (orchestrateur hors périmètre) dans `[tool.ruff].extend-exclude` pour que `uv run ruff check .` passe.
- **Implémentation :**
  - Projet Django (`config`) et application métier `qcm` câblés ; SQLite par défaut (`db.sqlite3`, base de test `test_db.sqlite3`).
  - Mode WAL activé via le récepteur `connection_created` (`config/db.py`), branché dans `QcmConfig.ready()` : `PRAGMA journal_mode=WAL;` + `PRAGMA synchronous=NORMAL;` (ignoré en base mémoire).
- **Invariants couverts :** aucun invariant spécifique (`T01.invariants = []`).
- **Tests (`qcm/tests/test_socle.py`) :** chargement Django + `qcm` installée, moteur SQLite, `journal_mode == "wal"`, WAL persistant sur fichier `.sqlite3`, `ROOT_URLCONF == "config.urls"`.
- **Validation (exit 0) :**
  - `uv run pytest -q` → 5 passed
  - `uv run ruff check .` → All checks passed!
  - `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 00:44:04] [T01] Initialisation Django & Outillage — Validé automatiquement (169.0s).

### T02 — Modèle de données canonique (`qcm/models.py`) (2026-12-09)

- **Fichiers créés :**
  - `qcm/models.py` (10 entités canoniques SPEC.md §3 + tables de liaison ordonnées `QuizQuestion` et `StepQuestion`)
  - `qcm/migrations/0001_initial.py`
  - `qcm/tests/test_modeles.py`
- **Entités & contraintes :** `Groupe`, `Student` (`code_etudiant` unique, `identifiant_insa` nullable/blank), `QuestionSet`, `Question` (`type_question` UNIQUE|MULTIPLE, `facteur_penalite` Decimal défaut `0.5`, `image` optionnel), `Choice` (`ordre` 0..5 unique par question, `clean` 2–6 choix et ≥ 1 `est_correct=True`), `Quiz`, `QuizQuestion` (unique `quiz`/`question`, ordre), `Session` (`code_session` 6 chars `^[A-Z0-9]{6}$` unique, `statut` ATTENTE|EN_COURS|PAUSE|TERMINEE, `etape_courante_index`, `duree_etape_sec=30`, `ends_at`, `remaining_seconds_on_pause`), `Step` (unique `session`/`index`, `clean` 1–4 questions), `StepQuestion`, `Participant` (unique `session`/`student`, `couleur_base_index`, `cookie_appareil`, `connecte`, `derniere_activite`), `Answer` (unique `participant`/`step`/`question`, `choix_selectionnes` JSON, `id_client` unique, `source` APPLI|PAPIER, `soumis_at`).
- **Invariants couverts :** aucun invariant spécifique (`T02.invariants = []`).
- **Validation (exit 0) :**
  - `uv run pytest qcm/tests/test_modeles.py -q` → 31 passed
  - `uv run ruff check .` → All checks passed!
  - `uv run pytest -q` → 36 passed
  - `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 00:47:46] [T02] Modèle de données canonique (qcm/models.py) — Validé automatiquement (222.0s).

### T03 — Fonctions pures : Couleurs, Symboles et Notation (2026-12-09)

- **Fichiers créés :**
  - `qcm/couleurs.py` — palette canonique `PALETTE` (0..3) : Bleu `#1D4ED8` `●`, Rouge `#B91C1C` `▲`, Vert `#15803D` `■`, Jaune/Or `#B45309` `◆`, avec `Couleur` (frozen dataclass), `couleur`, `couleur_hex`, `symbole`, `libelle`, `aria_label`, `index_valide`, `NB_COULEURS`.
  - `qcm/notation.py` — fonctions pures sans dépendance HTTP : `score_unique` (+1.0 exact / 0.0 abstention / -pénalité), `score_multiple` (0.0 abstention / -pénalité si choix faux / +|S|/|C| sinon), `score_question` (aiguillage), `note_finale` (somme bornée à ≥ 0) et `note_sur_20` (conversion proportionnelle).
  - `qcm/tests/test_couleurs.py` — oracle palette, symboles distincts et libellés `aria_label`.
  - `qcm/tests/test_notation.py` — oracle des trois branches `UNIQUE`, des trois branches `MULTIPLE`, de l'aiguillage et des conversions `/20`.
- **Invariants vérifiés :** `INV-UI-04` (chaque couleur doublée par un symbole distinct et un libellé textuel accessible).
- **Validation (exit 0) :**
  - `uv run pytest qcm/tests/test_couleurs.py qcm/tests/test_notation.py -q` → 50 passed
  - `uv run ruff check .` → All checks passed!
  - `uv run pytest -q` → 86 passed
  - `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 00:49:55] [T03] Fonctions pures : Couleurs, Symboles et Notation — Validé automatiquement (128.8s).

### T04 — Authentification Professeur & Contrôle d'accès (2026-12-09)

- **Fichiers créés :**
  - `qcm/views.py` — vues `accueil`, `rejoindre`, `LoginProfesseurView`, `LogoutProfesseurView` et `espace_professeur` (`@login_required`).
  - `qcm/securite.py` — helper `objet_du_proprietaire_ou_404` (isolation stricte par `proprietaire`, `Http404`).
  - `qcm/tests/test_securite.py` — oracle T04 (accueil public, pages publiques, redirection anonymous, login/logout, isolation par propriétaire).
  - `templates/qcm/` — `base.html`, `accueil.html`, `rejoindre.html`, `login.html`, `prof/tableau_de_bord.html` (templates dédiés, hors `/admin/`).
- **Fichiers modifiés :**
  - `qcm/urls.py` — routes `accueil`, `rejoindre`, `login`, `logout`, `espace_professeur`.
- **Implémentation :**
  - `/` public affichant uniquement « Rejoindre une séance » (`/rejoindre/`) et « Espace professeur » (`/accounts/login/`), sans lien `/admin/` ni action de déconnexion.
  - `/accounts/login/` et `/accounts/logout/` câblés sur `LoginView`/`LogoutView` (POST), redirections `LOGIN_REDIRECT_URL=/prof/` et `LOGOUT_REDIRECT_URL=/`.
  - `/prof/` protégé par `@login_required` (302 vers `/accounts/login/?next=/prof/` si anonyme) et filtré par `proprietaire=request.user`.
- **Invariants couverts :** `INV-AUTH-01`, `INV-AUTH-02`.
- **Validation (exit 0) :**
  - `uv run pytest qcm/tests/test_securite.py -q` → 10 passed
  - `uv run ruff check .` → All checks passed!
  - `uv run pytest -q` → 96 passed
  - `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 00:53:58] [T04] Authentification Professeur & Contrôle d'accès — Validé automatiquement (243.0s).

## [T05] Gestion des Groupes, Élèves et Imports (Web + CLI) — 2026-12-09

Fichiers créés :
- `qcm/services/__init__.py`, `qcm/services/participants.py` — génération de `code_etudiant` lisible unique et import transactionnel des participants (déduplication, sans écrasement).
- `qcm/management/commands/import_participants.py` — commande `manage.py import_participants` (résolution du groupe via `nom__iexact`).
- `qcm/forms.py` — formulaires `GroupeForm` et `StudentForm` (le propriétaire et le `code_etudiant` sont injectés par la vue).
- `qcm/tests/test_groupes.py`, `qcm/tests/test_import_participants.py` — couverture CRUD, isolation `proprietaire`, isolation INV-UI-02, codes lisibles uniques et imports CSV/JSON.
- `templates/qcm/prof/liste_groupes.html`, `form_groupe.html`, `detail_groupe.html`, `form_eleve.html` — templates dédiés (héritage `qcm/base.html`).
- `static/qcm/app.css`, `static/qcm/prof.css` — feuilles de style locales (aucun framework).

Fichiers modifiés :
- `qcm/views.py` — CRUD `Groupe`/`Student`, import Web, isolation stricte par `proprietaire` (INV-AUTH-02).
- `qcm/urls.py` — routes `/prof/groupes/...` hors `/admin/`.
- `templates/qcm/base.html` — bloc `feuilles` + liens CSS et navigation « Mes groupes ».

Invariants couverts et vérifiés :
- `INV-AUTH-02` : `@login_required` (redirection 302 anonyme) et contrôle `proprietaire` (403/404 pour un autre professeur) sur toutes les vues groupes/élèves.
- `INV-UI-02` : parcours 100 % dédiés (`templates/qcm/prof/`, `app.css` + `prof.css`), aucune redirection vers `/admin/`.

Résultats des commandes de validation :
- `uv run pytest qcm/tests/test_groupes.py qcm/tests/test_import_participants.py -q` → 32 passed
- `uv run ruff check .` → All checks passed
- `uv run pytest -q` → 128 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 00:58:42] [T05] Gestion des Groupes, Élèves et Imports (Web + CLI) — Validé automatiquement (284.2s).

- [2026-12-09 01:09:15] [T06] Banque de questions (QuestionSet) et Composition de Quiz — Validé automatiquement (632.9s).

## [T07] Algorithme de Rotation par Blocs & Création de séance — 2026-12-09

Fichiers créés :
- `config/reseau.py` — détection de l'IP LAN réelle (`ip_lan()`, sonde UDP sans paquet, retourne `None` si hors réseau).
- `qcm/services/seance.py` — cœur de la rotation : `generer_code_session` (6 caractères alphanumériques majuscules uniques via `secrets`), `decouper_en_blocs` (blocs consécutifs de taille max 4), `creer_seance` (code + `Step` + `Participant` transactionnels), `couleur_index_pour_etape` (`(i_p + r) mod T_k`), `index_local_etape`, `questions_etape`, `question_pour_participant`.
- `qcm/services/qr.py` — `url_connexion` (URL absolue visant l'IP LAN réelle si autorisée, repli sur l'hôte de la requête) et `generer_qr_png` / `qr_seance_png` (PNG via `qrcode`).
- `qcm/tests/test_repartition.py` — oracle découpage en blocs, code de séance, étapes par bloc, répartition équilibrée `couleur_base_index` modulo 4 et `INV-ROT-01` (chaque élève répond exactement une fois à chaque question du bloc).
- `qcm/tests/test_qr_url.py` — oracle URL LAN (`localhost`/`127.0.0.1` exclus), repli si IP non autorisée/absente, validité du PNG et cohérence `ALLOWED_HOSTS`.

Fichiers modifiés :
- `config/settings.py` — `ALLOWED_HOSTS` complété dynamiquement par l'IP LAN détectée (avec `:8000`), pour autoriser l'URL du QR code.
- `qcm/services/__init__.py` — réexport des nouveaux services (`creer_seance`, `decouper_en_blocs`, `generer_code_session`, `couleur_index_pour_etape`, `question_pour_participant`, `url_connexion`, `qr_seance_png`…).

Invariants couverts et vérifiés :
- `INV-ROT-01` : sur les `T_k` étapes du bloc `B_k`, chaque participant répond exactement une fois à chacune des `T_k` questions (test paramétré sur 1 à 13 questions).

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_repartition.py qcm/tests/test_qr_url.py -q` → 47 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 226 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 01:15:52] [T07] Algorithme de Rotation par Blocs & Création de séance — Validé automatiquement (396.5s).

## [T08] Machine à états de séance & Contrôles professeur — 2026-12-09

Fichiers créés :
- `qcm/services/pilotage.py` — machine à états de `Session.statut` avec horloge injectable (`now`) : `demarrer`, `mettre_en_pause` (`remaining_seconds_on_pause = max(0, ceil(ends_at - now))`), `reprendre`, `ajouter_temps` (+15 s sur `ends_at` ou sur le temps figé), `etape_suivante` (ou passage `TERMINEE` après la dernière étape), `etape_precedente`, `terminer` et `actualiser_etat` (clôture/avance automatique dès `now >= ends_at` en conservant la cadence ; la `PAUSE` ne s'expire jamais). Helpers `dernier_index`, `nombre_etapes`, `temps_restant`, constante `SECONDES_AJOUT_DEFAUT = 15`.
- `qcm/tests/test_timer.py` — oracle des transitions et du minuteur (chaque action, chaque transition invalide, arrondi supérieur, bornage à 0, expiration à la seconde exacte, cadence après retard, pause figée).
- `qcm/tests/test_pilotage.py` — oracle des vues de pilotage (protection `INV-AUTH-02`, isolation `proprietaire`, contrôles affichés par statut, application des actions, CSRF, 405/404).
- `templates/qcm/prof/pilotage.html` — vue de pilotage dédiée (hérite de `qcm/base.html`, formulaires POST CSRF par action, badge de statut, participants).

Fichiers modifiés :
- `qcm/views.py` — `pilotage_seance` (GET `/prof/seance/<code>/`) et `action_seance` (POST `/prof/seance/<code>/<action>/`), isolation par `objet_du_proprietaire_ou_404`, `actualiser_etat` avant affichage, erreurs de transition remontées via `messages`.
- `qcm/urls.py` — routes `pilotage_seance` et `action_seance` (hors `/admin/`).
- `static/qcm/prof.css` — badges de statut (`ATTENTE`, `EN_COURS`, `PAUSE`, `TERMINEE`) et liste de participants.

Invariants couverts et vérifiés :
- `INV-AUTH-02` : `/prof/seance/...` anonyme → 302 vers `/accounts/login/` ; accès d'un autre professeur → 404 (lecture et action).

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_pilotage.py qcm/tests/test_timer.py -q` → 47 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 273 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 01:21:08] [T08] Machine à états de séance & Contrôles professeur — Validé automatiquement (316.4s).

- [2026-12-09 01:41:53] [T09] Connexion Élève et Verrouillage par Cookie HttpOnly — Validé automatiquement (644.9s).

## [T10] Endpoint de Polling Élève (`/api/seance/<code>/etat/`) — 2026-12-09

Fichiers créés :
- `qcm/services/etat_eleve.py` — `etat_pour_participant(session, participant)` : construit le payload strictement minimal (8 clés), calcule `couleur_index` par la rotation `(i_p + r) mod T_k`, `couleur_hex`/`symbole` via `qcm.couleurs`, `nb_choix` depuis les choix de la question ciblée et `deja_repondu` via l'existence d'une `Answer` pour `(participant, step, question)`.
- `qcm/tests/test_api_eleve.py` — oracle T10 : authentification par cookie d'appareil (403 sans cookie/falsifié, 404 code inconnu, 405 hors GET), payload exact de 8 clés, valeurs `ATTENTE`/`EN_COURS`, sérialisation ISO de `ends_at`, suivi de la rotation couleur/question, bascule `deja_repondu`, et absence totale des marqueurs et clés `enonce`, `texte`, `est_correct`, `reponse` dans le JSON et le HTML élève.

Fichiers modifiés :
- `qcm/views.py` — vue `etat_seance_eleve` (`@require_GET`) retournant `JsonResponse` ; refus JSON minimaux (403 sans cookie valide, 404 séance inconnue).
- `qcm/urls.py` — route `api/seance/<str:code_session>/etat/` (`name="etat_seance_eleve"`).
- `qcm/services/__init__.py` — réexport de `etat_pour_participant`.

Invariants couverts et vérifiés :
- `INV-SEC-01` : l'API ne sérialise que 8 clés autorisées et le HTML élève ne contient aucun énoncé, texte de choix, indicateur de correction ou réponse. Vérifié par des marqueurs uniques recherchés à la fois dans le JSON brut et dans le texte visible du HTML.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_api_eleve.py -q` → 11 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 307 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

- [2026-12-09 01:48:46] [T10] Endpoint de Polling Élève (/api/seance/<code>/etat/) — Validé automatiquement (412.6s).

## [T11] Soumission des réponses (`/api/seance/<code>/repondre/`) & Mode dégradé — 2026-12-09

Fichiers créés :
- `qcm/services/reponses.py` — `normaliser_choix`, `enregistrer_reponse` et `ErreurReponse` : validation de `step_index`/`choix`/`id_client`, fenêtre `statut == EN_COURS` et `now <= ends_at` (tolérance `0 ms`), idempotence par `id_client`, conflit `409` sur réponse définitive, création transactionnelle `source='APPLI'`.
- `static/qcm/eleve.js` — polling d'état, grille `A..F`, sélection multiple, `localStorage` (`qcm:file:<séance>:<participant>`), backoff exponentiel `1→2→4→8→16→30 s`, reprise sur `online`/`storage`, confirmation « Réponse enregistrée » uniquement après un HTTP `200`.
- `static/qcm/eleve.css` — base mobile-first (`100dvh`, grille tactile `64px`, bandeau couleur/symbole, minuteur).
- `qcm/tests/test_reponses.py` — 27 tests API/service (auth cookie, fenêtre temporelle exacte, idempotence, conflits, payload invalide, absence de fuite).
- `qcm/tests/test_parcours_v1.py` — parcours complet connexion → état → soumission → relecture, retry idempotent, contrôle statique de la file JS.

Fichiers modifiés :
- `qcm/views.py` — vue `repondre_seance_eleve` (`@require_POST`) et contexte enrichi de `seance_eleve` (couleur initiale, état sérialisé).
- `qcm/urls.py` — route `api/seance/<code_session>/repondre/` (`name="repondre_seance_eleve"`).
- `qcm/services/__init__.py` — réexports `ErreurReponse`, `enregistrer_reponse`, `normaliser_choix`.
- `templates/qcm/base.html` — bloc `{% block scripts %}`.
- `templates/qcm/eleve/seance.html` — interface de réponse (couleur/symbole, minuteur, grille `A..F`, états, `json_script` initial).
- `TASKS.json`, `docs/ROADMAP.md` — statut `done` et cases cochées.

Invariants couverts et vérifiés :
- `INV-SEC` : cookie d'appareil obligatoire, idempotence et réponse définitive, refus hors délai.
- `INV-SEC-01` : la réponse JSON de soumission ne contient ni énoncé, ni texte de choix, ni indicateur de correction ; le HTML élève reste exempt de tout contenu métier.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_reponses.py qcm/tests/test_parcours_v1.py -q` → 41 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 348 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

## [T12] Design System de base (`base.html`, `app.css`, Polices locales) — 2026-12-09

Fichiers créés :
- `static/qcm/fonts/AtkinsonHyperlegible-{Regular,Bold,Italic,BoldItalic}.ttf` et `OFL.txt` — police locale (licence OFL) téléchargée depuis Google Fonts.
- `qcm/tests/test_accessibilite.py` — 29 tests : fichiers statiques, 4 `@font-face` locales, tokens `:root`, focus `2px`, boutons `44px`, badges/alertes, navigation, feuilles dédiées, alertes flash uniques, symboles de couleur.

Fichiers modifiés :
- `static/qcm/app.css` — design system complet (tokens SPEC §7 bis, typographie, navigation, cartes, boutons, formulaires, tableaux, badges, alertes, listes, accueil responsive).
- `templates/qcm/base.html` — suppression du CSS inline, lien d'évitement, navigation professeur avec page active, messages Django centralisés, bloc `scripts`.
- `templates/qcm/accueil.html` — accueil en deux cartes (uniquement les deux actions `INV-AUTH-01`).
- `templates/qcm/prof/*.html` — suppression des blocs de messages dupliqués ; chargement de `prof.css` sur le tableau de bord.
- `config/settings.py` — `STATICFILES_DIRS` et `STATIC_ROOT` (les assets racine `static/` étaient introuvables par `staticfiles`).
- `TASKS.json`, `docs/ROADMAP.md` — statut `done` et case cochée.

Invariants couverts et vérifiés :
- `INV-UI-02` : chaque page métier charge `app.css` + sa feuille dédiée ; aucun lien `/admin/`.
- `INV-UI-04` : chaque couleur canonique porte un symbole et un libellé accessible, repris par `aria-label` côté élève.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_accessibilite.py -q` → 29 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 377 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

## [T13] Espace Professeur & Écran Pré-séance temps réel (`prof.css`, `participants.js`) — 2026-12-09

Fichiers créés :
- `qcm/tests/conftest.py` — fixtures partagées `prof`, `autre_prof`, `groupe`, `eleves`, `banque`, `quiz`, `seance`, `client_prof`, `client_autre` pour les tickets UI.
- `static/qcm/participants.js` — polling 2 s de `.../participants/etat/`, bascule `vignette-participant--connecte` et compteurs sans rechargement, pause quand l'onglet est masqué.
- `templates/qcm/prof/form_seance.html` — formulaire de création de séance.
- `qcm/tests/test_prof_ui.py` — 32 tests : tableau de bord en cartes, création de séance, isolation, grille temps réel, endpoint JSON, confirmations, script et CSS.

Fichiers modifiés :
- `qcm/forms.py` — `SessionForm` (QCM et groupe limités au propriétaire, durée 5–600 s).
- `qcm/views.py` — `creer_seance_vue`, `etat_participants_seance`, tableau de bord enrichi (compteurs) et `nombre_connectes` dans le pilotage.
- `qcm/urls.py` — routes `prof/seances/nouvelle/` et `prof/seance/<code>/participants/etat/`.
- `templates/qcm/prof/tableau_de_bord.html` — cartes d'indicateurs, listes de ressources et séances avec actions.
- `templates/qcm/prof/participants.html` — grille `data-participant`/`data-connecte`, compteurs, script de polling, reset confirmé.
- `templates/qcm/prof/pilotage.html` — participants temps réel, compteurs, confirmation de fin de séance.
- `static/qcm/prof.css` — tableau de bord, cartes, séances, grille responsive, vignettes vertes `#DCFCE7`/`#16A34A`.

Invariants couverts et vérifiés :
- `INV-AUTH-02` : tableau de bord, création de séance et endpoint temps réel isolés par `proprietaire` (302 anonyme, 404 autre professeur).
- `INV-UI-02` : espace professeur entièrement hors `/admin/`, avec `app.css` + `prof.css`.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_prof_ui.py qcm/tests/test_pilotage.py qcm/tests/test_participants.py -q` → 49 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 399 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

## [T14] Vue Tableau Vidéoprojecteur plein écran (`tableau.css`, `tableau.js`) — 2026-12-09

Fichiers créés :
- `templates/qcm/prof/tableau.html` — vue plein écran sans en-tête ni bouton : bandeau ≤ 12 %, grille adaptative, cartes colorées, QR de pré-séance, minuteur et compteur.
- `static/qcm/tableau.css` — 16:9 `100vw`/`100vh`, zéro débordement, grilles 1/2/2×2, bordure `6px`, minuteur géant avec alerte pulsée, QR.
- `static/qcm/tableau.js` — minuteur 250 ms, polling 2 s, compteur `X / Y`, rechargement au changement d'étape/statut, rendu KaTeX sécurisé.
- `static/qcm/katex/` — distribution KaTeX 0.16.11 locale (`katex.min.css`, `katex.min.js`, 20 polices woff2).
- `qcm/tests/test_tableau_ui.py` — 34 tests : accès, plein écran, absence de bouton (`INV-UI-01`), grilles 1–4, couleurs/symboles `aria-label`, KaTeX, image, QR, compteur, endpoint.

Fichiers modifiés :
- `qcm/views.py` — `tableau_seance`, `etat_tableau_seance`, `qr_seance` et helper `_step_courant`.
- `qcm/urls.py` — routes `.../tableau/`, `.../tableau/etat/` et `.../qr.png`.
- `templates/qcm/base.html` — blocs `entete`, `classe_body`, `classe_main` pour permettre un affichage plein écran sans navigation.
- `templates/qcm/prof/pilotage.html` et `tableau_de_bord.html` — lien vers la vue Tableau.
- `config/urls.py` — service des médias en `DEBUG` (images de questions).
- `TASKS.json`, `docs/ROADMAP.md`.

Invariants couverts et vérifiés :
- `INV-UI-01` : zéro `<button>`, `<form>` ni URL d'action de pilotage dans le DOM du Tableau.
- `INV-UI-04` : chaque carte porte sa couleur canonique, son symbole et un `aria-label` complet.
- `INV-UI-02` : `app.css` + `tableau.css` (+ KaTeX) chargées sur la vue.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_tableau_ui.py qcm/tests/test_accessibilite.py qcm/tests/test_pilotage.py -q` → 74 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 427 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

## [T15] Interface Élève Mobile-first (`eleve.css`, `eleve.js`) — 2026-12-09

Fichiers créés :
- `qcm/tests/test_eleve_ui.py` — 32 tests : page autonome sans navigation, bandeau couleur/symbole `aria-label`, états serveur (attente, pause, terminé, en cours), `deja_repondu`, CSS mobile-first, boutons `A..F`, file résiliente, zéro fuite.

Fichiers modifiés :
- `templates/qcm/eleve/seance.html` — page plein écran sans en-tête professeur, classe `body.page-eleve` / `main.contenu-eleve`, états initiaux rendus côté serveur, consigne de sélection, libellés accessibles.
- `static/qcm/eleve.css` — `100dvh`, `overflow-x: hidden`, largeur 360–430 px, boutons `64×64`, grille tactile, variantes d'alerte/succès/info, `minuteur--alerte`, `prefers-reduced-motion`, support 320 px.
- `static/qcm/eleve.js` — machine d'état complète (attente, pause, en cours, expiré, terminé, hors-ligne), expiration locale, classes de message, reprise périodique de la file toutes les 2 s, confirmation uniquement après HTTP `200`.

Invariants couverts et vérifiés :
- `INV-SEC-01` : aucun énoncé, texte de choix, indicateur de correction ni réponse dans le HTML/JS élève.
- `INV-UI-03` : viewport mobile, `100dvh`, `overflow-x: hidden` et grilles `minmax(0, 1fr)`.
- `INV-UI-04` : bandeau couleur + symbole + libellé textuel et `aria-label` ; boutons tactiles ≥ 64 px.
- `INV-UI-02` : `app.css` + `eleve.css` chargées.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_eleve_ui.py qcm/tests/test_accessibilite.py qcm/tests/test_api_eleve.py -q` → 59 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 446 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

## [T16] Page Résultats et Export CSV INSA (`qcm/resultats.py`, `qcm/exports.py`) — 2026-12-09

Fichiers créés :
- `qcm/resultats.py` — `lettres_selection`, `score_reponse`, `resultats_seance` : normalisation lettres/ordres/IDs, barème `qcm.notation`, notes brutes et `/20`, détail par question, taux de réussite et moyenne par question.
- `qcm/exports.py` — CSV UTF-8 avec BOM, séparateur `;`, décimales françaises, colonnes `identifiant_insa`, `code_etudiant`, `nom`, `prenom`, `note_brute`, `note_sur_20` puis `Q1..QN`.
- `templates/qcm/prof/resultats.html` — synthèse en cartes, notes par élève, taux de réussite par question, bouton d'export.
- `qcm/tests/test_resultats.py` — 18 tests : normalisation, barème, plancher 0, réponses papier, taux, vue et isolation.
- `qcm/tests/test_exports.py` — 10 tests : BOM, en-têtes, valeurs, parsing, INSA vide/présent, absence d'énoncé, HTTP et isolation.

Fichiers modifiés :
- `qcm/views.py` — `resultats_vue` et `export_resultats_csv` (`Content-Disposition`).
- `qcm/urls.py` — routes `.../resultats/` et `.../resultats/export.csv`.
- `static/qcm/prof.css` — tables de résultats, notes colorées, défilement horizontal.
- `templates/qcm/prof/pilotage.html` et `tableau_de_bord.html` — liens vers les résultats.
- `TASKS.json`, `docs/ROADMAP.md`.

Invariants couverts et vérifiés :
- `INV-AUTH-02` : vues résultats et export protégées par session et `proprietaire` (302 anonyme, 404 autre professeur).
- `INV-UI-02` : page métier dédiée avec `app.css` + `prof.css`, aucun `/admin/`.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_resultats.py qcm/tests/test_exports.py -q` → 28 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 474 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

## [T17] Mode Papier (Feuille imprimable, Saisie et Fusion) — 2026-12-09

Fichiers créés :
- `qcm/papier.py` — `enregistrer_reponse_papier` et `ResultatPapier` : création `source='PAPIER'`, correction d'une saisie papier, refus d'écrasement d'une réponse `APPLI` (`INV-PAP-01`), normalisation des choix.
- `templates/qcm/prof/feuille_reponse.html` — feuille A4 imprimable, une section par élève avec code étudiant, INSA, questions et cases `A..F`.
- `templates/qcm/prof/saisie_papier.html` — formulaire de saisie manuelle, rappel de la règle de fusion et table des réponses existantes avec leur source.
- `static/qcm/papier.css` — mise en page écran + `@media print` (`@page A4`, sauts de page, masquage navigation).
- `qcm/tests/test_saisie_papier.py` — 19 tests : service, fusion stricte, feuille, formulaire, isolation.

Fichiers modifiés :
- `qcm/forms.py` — `ParticipantChoiceField` et `PapierForm` (participants et questions limités à la séance, validation des lettres).
- `qcm/views.py` — `feuille_reponse` et `saisie_papier` (messages succès/avertissement `INV-PAP-01`).
- `qcm/urls.py` — routes `.../feuille/` et `.../papier/`.
- `templates/qcm/prof/pilotage.html` — lien « Papier ».
- `TASKS.json`, `docs/ROADMAP.md`.

Invariants couverts et vérifiés :
- `INV-PAP-01` : une réponse `APPLI` existante n'est jamais modifiée par une saisie papier (service et vue testés, sélection et source inchangées).
- `INV-AUTH-02` : feuille et saisie protégées par session et `proprietaire` (302 anonyme, 404 autre professeur).
- `INV-UI-02` : pages métier dédiées, aucun `/admin/`.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_saisie_papier.py -q` → 19 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 493 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected

## [T18] Tests Smoke Visuels & E2E Adversariaux (Playwright) — 2026-12-09

Fichiers créés :
- `qcm/tests/test_ui_layout.py` — 6 tests Playwright sur serveur live : Tableau `1280×720` (0 erreur console, 0 débordement horizontal/vertical, `app.css` + `tableau.css` chargées, police locale appliquée, 0 bouton/formulaire/lien de pilotage), Élève `390×844` et `360×640` (0 débordement, boutons ≥ 44 px, aucune navigation professeur), soumission réelle jusqu'à « Réponse enregistrée », et deux navigateurs concurrents sur le même `code_etudiant` (HTTP 403).
- `static/fonts/` — copie de service des polices Atkinson pour que `url("../fonts/...")` depuis `app.css` pointe une URL réellement servie (le test T12 commité exige ce chemin littéral ; aucun test n'a été modifié).

Fichiers modifiés :
- `pyproject.toml` / `uv.lock` — dépendance de développement `playwright`.
- `templates/qcm/base.html` — favicon SVG inline (évite un 404 console en E2E).
- `qcm/tests/conftest.py` — fixture autouse ajoutant l'IP LAN courante à `ALLOWED_HOSTS` (réseau de développement changeant entre l'import des settings et les tests).
- `TASKS.json`, `docs/ROADMAP.md`.

Invariants couverts et vérifiés :
- `INV-UI-01` : aucun bouton de pilotage sur la vue Tableau (vérifié dans le DOM réel Playwright).
- `INV-UI-02` : feuilles `app.css` + feuille dédiée effectivement chargées dans le navigateur.
- `INV-UI-03` : `scrollWidth <= innerWidth` en `1280×720`, `390×844` et `360×640` ; zones tactiles ≥ 44×44 px.
- `INV-SEC` : second navigateur refusé en HTTP 403 avec message explicite.

Résultats des commandes de validation (exit 0) :
- `uv run pytest qcm/tests/test_ui_layout.py -q` → 6 passed
- `uv run ruff check .` → All checks passed!
- `uv run pytest -q` → 499 passed
- `uv run python manage.py makemigrations --check --dry-run` → No changes detected
