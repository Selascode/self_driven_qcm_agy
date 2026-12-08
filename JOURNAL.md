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

*(À compléter à chaque clôture de ticket `T01` à `T18`)*
