# ROADMAP — Application de QCM en direct (Mode Self-Driven)

> **Plan d'exécution incrémental pour développement autonome (Zero-Touch).**
> Chaque ticket (`TXX`) correspond à **une tâche atomique** dans `TASKS.json` et **un commit Git**.
> **Règle d'or :** Ne jamais cocher `[x]` sans que les oracles automatiques (`uv run ruff check .`, `uv run pytest -q` et les invariants `INV-*` associés) soient au vert.

Légende : `[ ]` à faire · `[~]` en cours · `[x]` fait et vérifié · `[!]` bloqué

---

## Phase 1 — Socle, Modèles canoniques et Moteur pur

Objectif : poser l'architecture finale dès le départ (incluant `Groupe` et `QuestionSet`) sans dette ni migration corrective ultérieure.

- [ ] **T01 — Initialisation Django & Outillage**
  - Structure `config/` et `qcm/`, SQLite en mode WAL, configuration `pyproject.toml` (`ruff`, `pytest-django`), vérification `makemigrations --check`.
  - *Oracle :* `uv run pytest -q` et `uv run ruff check .` retournent `0`.
- [x] **T02 — Modèle de données canonique (`qcm/models.py`)**
  - Implémentation des 10 entités de `SPEC.md` §3 (`Groupe`, `Student`, `QuestionSet`, `Question`, `Choice`, `Quiz`, `QuizQuestion`, `Session`, `Step`, `Participant`, `Answer`) avec contraintes d'intégrité (`unique_together`, 2 à 6 choix, `identifiant_insa` optionnel, `source` APPLI/PAPIER).
  - *Oracle :* `qcm/tests/test_modeles.py`.
- [ ] **T03 — Fonctions pures : Couleurs, Symboles et Notation**
  - Palette canonique `qcm/couleurs.py` (4 couleurs Hex + symboles `● ▲ ■ ◆`).
  - Barème pur `qcm/notation.py` (`UNIQUE`, `MULTIPLE`, pénalités négatives, plancher final à `0`, note `/20`).
  - *Oracle :* `qcm/tests/test_couleurs.py`, `qcm/tests/test_notation.py`.

---

## Phase 2 — Authentification, Groupes et Banque de questions

Objectif : offrir au professeur une gestion complète hors Django Admin brut, avec isolation stricte par propriétaire.

- [x] **T04 — Authentification Professeur & Contrôle d'accès**
  - Page d'accueil publique `/` (uniquement « Rejoindre » et « Espace professeur »), vues `/accounts/login/` et `/accounts/logout/`, décorateurs de propriété sur toutes les vues `/prof/...`.
  - *Invariants :* `INV-AUTH-01`, `INV-AUTH-02`.
  - *Oracle :* `qcm/tests/test_securite.py`.
- [x] **T05 — Gestion des Groupes, Élèves et Imports (Web + CLI)**
  - CRUD `Groupe` et `Student` dans l'espace professeur, génération automatique d'identifiant lisible sans PIN (`code_etudiant`, ex. `MARIE-DUP33`).
  - Import transactionnel CSV/JSON (interface Web + commande `manage.py import_participants` avec recherche insensible à la casse `nom__iexact`).
  - *Oracle :* `qcm/tests/test_groupes.py`, `qcm/tests/test_import_participants.py`.
- [ ] **T06 — Banque de questions (`QuestionSet`) et Composition de `Quiz`**
  - CRUD `QuestionSet` / `Question` / `Choice` (support KaTeX et images), composition ordonnée d'un `Quiz` depuis la banque.
  - Import transactionnel CSV/JSON de questions (Web + commande `manage.py import_quiz`) avec validation stricte (2–6 choix, ≥ 1 correct).
  - *Oracle :* `qcm/tests/test_banque_v3.py`, `qcm/tests/test_import_questions.py`.

---

## Phase 3 — Moteur de séance, Rotation par blocs et Sécurité appareil

Objectif : garantir la logique temps réel, la répartition anti-triche et le verrouillage de session côté serveur.

- [ ] **T07 — Algorithme de Rotation par Blocs & Création de séance**
  - Découpage automatique du `Quiz` en paquets de taille max 4, génération des `Step`, attribution cyclique Round-Robin (`(i_p + r) mod T_k`) des couleurs/questions.
  - Génération du `code_session` (6 caractères) et du QR code utilisant l'IP LAN réelle (`ALLOWED_HOSTS` configuré).
  - *Invariant :* `INV-ROT-01`.
  - *Oracle :* `qcm/tests/test_repartition.py`, `qcm/tests/test_qr_url.py`.
- [x] **T08 — Machine à états de séance & Contrôles professeur**
  - Transitions `ATTENTE` → `EN_COURS` ↔ `PAUSE` → `TERMINEE`.
  - Actions serveur : Démarrer, Pause (`remaining_seconds_on_pause`), Reprendre, Ajouter temps (+15s), Étape suivante/précédente, Terminer, et passage automatique lorsque `now >= ends_at`.
  - *Oracle :* `qcm/tests/test_pilotage.py`, `qcm/tests/test_timer.py`.
- [ ] **T09 — Connexion Élève et Verrouillage par Cookie `HttpOnly`**
  - Liaison première connexion ↔ `cookie_appareil` signé `HttpOnly` (`SameSite=Lax`).
  - Refus `HTTP 403` sur prise de contrôle depuis un autre appareil ou changement d'élève sur le même appareil ; réinitialisation par le professeur depuis la vue Participants.
  - *Invariants :* `INV-SEC-*`.
  - *Oracle :* `qcm/tests/test_auth_eleve.py`, `qcm/tests/test_participants.py`.

---

## Phase 4 — API Temps réel et Résilience réseau

Objectif : assurer le zéro-fuite d'énoncé, l'idempotence et la survie aux coupures Wi-Fi en amphithéâtre.

- [ ] **T10 — Endpoint de Polling Élève (`/api/seance/<code>/etat/`)**
  - Payload minimal (`statut`, `step_index`, `ends_at`, `couleur_index`, `couleur_hex`, `symbole`, `nb_choix`, `deja_repondu`).
  - Garantie stricte d'absence des champs `enonce`, `texte`, `est_correct`, `reponse` dans le JSON et le HTML élève.
  - *Invariant :* `INV-SEC-01`.
  - *Oracle :* `qcm/tests/test_api_eleve.py`.
- [ ] **T11 — Soumission des réponses (`/api/seance/<code>/repondre/`) & Mode dégradé**
  - Validation stricte de `ends_at` (tolérance `0 ms`, rejet `HTTP 410`/`403` hors délai).
  - Réponse définitive (`HTTP 409` sur doublon d'un autre `id_client`), idempotence (`HTTP 200` si même `id_client`).
  - File d'attente `localStorage` + backoff exponentiel dans `static/qcm/eleve.js`, écran « Réponse enregistrée » uniquement après accusé `200`.
  - *Oracle :* `qcm/tests/test_reponses.py`, `qcm/tests/test_parcours_v1.py`.

---

## Phase 5 — Design System et Interfaces Métier (UX/UI)

Objectif : livrer une interface complète, accessible et calibrée pour vidéoprojecteur 16:9 et smartphone, sans jamais renvoyer vers `/admin/`.

- [ ] **T12 — Design System de base (`base.html`, `app.css`, Polices locales)**
  - Intégration locale d'`Atkinson Hyperlegible`, variables CSS `:root` (palette neutre, surfaces, focus visible, badges, alertes flash), barre de navigation professeur.
  - *Invariant :* `INV-UI-02`.
  - *Oracle :* `qcm/tests/test_accessibilite.py`.
- [ ] **T13 — Espace Professeur & Écran Pré-séance temps réel (`prof.css`, `participants.js`)**
  - Tableau de bord, gestion des QCM/Groupes, vue de pilotage de séance et grille pré-séance (vignettes élèves passant au vert en direct par polling + bouton reset appareil).
  - *Oracle :* `qcm/tests/test_pilotage.py`, `qcm/tests/test_participants.py`.
- [ ] **T14 — Vue Tableau Vidéoprojecteur plein écran (`tableau.css`, `tableau.js`)**
  - Affichage 100 % largeur (grille 1, 2 ou 2×2 sans scroll vertical), bande couleur + symbole, rendu KaTeX et images, minuteur géant (alerte < 10 s), compteur de réponses, QR code en pré-séance.
  - **Zéro bouton de pilotage** dans le DOM.
  - *Invariant :* `INV-UI-01`, `INV-UI-04`.
  - *Oracle :* `qcm/tests/test_accessibilite.py`, `qcm/tests/test_pilotage.py`.
- [ ] **T15 — Interface Élève Mobile-first (`eleve.css`, `eleve.js`)**
  - Parcours complet sur `100dvh` sans scroll horizontal, bandeau « Couleur + Symbole », boutons tactiles `A..F` ≥ `64px` (WCAG AA), gestion de tous les états (attente, répondu, expiré, terminé, hors-ligne).
  - *Invariants :* `INV-UI-03`, `INV-UI-04`.
  - *Oracle :* `qcm/tests/test_accessibilite.py`, `qcm/tests/test_api_eleve.py`.

---

## Phase 6 — Résultats, Mode Papier et Exports INSA

Objectif : rendre les notes immédiatement exploitables par l'enseignant et couvrir les pannes de téléphone.

- [ ] **T16 — Page Résultats et Export CSV INSA (`qcm/resultats.py`, `qcm/exports.py`)**
  - Vue synthèse par séance (notes par élève, détail par question, taux de réussite par question).
  - Export CSV UTF-8 avec BOM incluant `identifiant_insa`, `code_etudiant`, `nom`, `prenom`, `note_brute`, `note_sur_20` et scores par question.
  - *Oracle :* `qcm/tests/test_resultats.py`, `qcm/tests/test_exports.py`.
- [ ] **T17 — Mode Papier (Feuille imprimable, Saisie et Fusion)**
  - Génération de la feuille réponse imprimable (PDF/HTML print) et formulaire professeur de saisie manuelle (`source='PAPIER'`).
  - Règle de fusion stricte : une réponse `APPLI` n'est jamais écrasée par une saisie `PAPIER`.
  - *Invariant :* `INV-PAP-01`.
  - *Oracle :* `qcm/tests/test_saisie_papier.py`.

---

## Phase 7 — Recette E2E, Audit Visuel et Finitions

Objectif : valider l'application de bout en bout comme un utilisateur réel avant livraison finale.

- [ ] **T18 — Tests Smoke Visuels & E2E Adversariaux (Playwright)**
  - Vérification automatique (1280×720 Tableau & 390×844 Élève) : 0 erreur console JS, 0 débordement horizontal, chargement CSS effectif, boutons ≥ 44×44px, simulation de 2 navigateurs concurrents sur le même identifiant.
  - *Invariants :* `INV-UI-02`, `INV-UI-03`, `INV-SEC-*`.
  - *Oracle :* `qcm/tests/test_ui_layout.py`.

---

## Suivi d'avancement (Orchestrateur)

| Phase | Tickets | Statut | Progression |
| :--- | :--- | :--- | :--- |
| 1. Socle & Notation | `T01` – `T03` | En attente | 0 / 3 |
| 2. Auth, Groupes & Banque | `T04` – `T06` | En attente | 0 / 3 |
| 3. Séance, Rotation & Sécurité | `T07` – `T09` | En attente | 0 / 3 |
| 4. API Temps Réel & Résilience | `T10` – `T11` | En attente | 0 / 2 |
| 5. Design System & UX/UI | `T12` – `T15` | En attente | 0 / 4 |
| 6. Résultats, Papier & Exports | `T16` – `T17` | En attente | 0 / 2 |
| 7. Recette E2E & Visuelle | `T18` | En attente | 0 / 1 |