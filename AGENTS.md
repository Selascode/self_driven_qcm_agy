# AGENTS.md — Contrat de gouvernance autonome (Zero-Touch)

> **Hiérarchie de vérité :** `AGENTS.md` prime sur la sécurité, l'outillage et la stack. `docs/SPEC.md` prime sur les règles métier, les contrats de données, les invariants `INV-*` et l'UX/UI. `TASKS.json` et `docs/ROADMAP.md` fixent l'ordre d'exécution.

---

## 1. Stack technique imposée

- **Langage & gestionnaire :** Python 3.12+, environnement géré exclusivement par `uv` (`pyproject.toml`, `uv.lock`).
- **Backend :** Django (structure cible `config/` pour le projet et `qcm/` pour l'application métier).
- **Base de données :** SQLite en mode `WAL` (`PRAGMA journal_mode=WAL;`).
- **Frontend :** HTML5, CSS3 et JavaScript **vanilla** uniquement (aucun framework frontend lourd de type React/Vue/Angular/Tailwind CDN ; polices locales `Atkinson Hyperlegible` dans `static/qcm/fonts/`).
- **Outils qualité :** `ruff`, `pytest`, `pytest-django`, `qrcode[pil]`.

---

## 2. Règle TDD autonome & protection des tests

1. Pour chaque ticket `TXX` de `TASKS.json`, écrire les tests automatisés dans `qcm/tests/` couvrant les critères d'acceptation et les invariants `INV-*` associés de `docs/SPEC.md` **avant ou pendant** l'implémentation.
2. **Immutabilité post-validation :** Une fois un ticket validé et commité, il est **strictement interdit** de modifier, supprimer ou affaiblir ses fichiers de test dans `qcm/tests/`.
3. Si un test existant échoue, corriger uniquement le code métier ou de configuration — **jamais** le test pour le faire passer.

---

## 3. Interdits absolus

- **Interdiction de lire, afficher ou modifier `.env`** (ou tout fichier de secrets).
- **Interdiction de contourner un test en échec** (`skip`, `xfail`, suppression d'assertion, mock abusif).
- **Interdiction de rediriger les parcours professeur principaux vers `/admin/`** (création/pilotage de séance, gestion/import de groupes et QCM, consultation/export des résultats, mode papier) : toutes les vues métier utilisent des templates dédiés héritant de `templates/qcm/base.html` (`INV-UI-02`).
- **Interdiction de fuite côté élève (`INV-SEC-01`) :** les clés/contenus `enonce`, `texte`, `est_correct` et `reponse` ne doivent jamais apparaître dans l'API ou le HTML servis aux élèves.
- **Interdiction de boutons de pilotage sur la vue Tableau (`INV-UI-01`)**.

---

## 4. Commandes de validation obligatoires

Avant toute clôture de ticket et tout commit, exécuter et obtenir un code de sortie `0` sur :

```bash
uv run ruff check .
uv run pytest -q
uv run python manage.py makemigrations --check --dry-run
```

Le script de vérification global `.openhands/verify.sh` enchaîne `uv run ruff check .` et `uv run pytest -q` et échoue au moindre avertissement ou test rouge.

---

## 5. Protocole d'exécution et traçabilité

1. **Ordre strict :** Traiter les tickets de `TASKS.json` un par un dans l'ordre (`T01` → `T18`), sans anticiper les tickets suivants.
2. **Validation ciblée puis globale :** Valider la `test_command` du ticket, puis les trois commandes de validation ci-dessus.
3. **Traçabilité obligatoire (`JOURNAL.md`) :** À chaque ticket terminé, ajouter une entrée dans `JOURNAL.md` précisant :
   - l'identifiant et le titre du ticket (`TXX`) ;
   - les fichiers créés ou modifiés ;
   - les invariants `INV-*` couverts et vérifiés ;
   - le résultat des commandes de validation.
4. **Clôture atomique :** Mettre `"status": "done"` dans `TASKS.json`, cocher `[x]` dans `docs/ROADMAP.md`, puis effectuer **un commit Git atomique** par ticket.
