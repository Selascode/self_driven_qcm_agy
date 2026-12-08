# SPEC — Application de QCM en direct (PAO INSA Rouen)

> **Source de vérité fonctionnelle et technique.**
> En cas de conflit avec `AGENTS.md`, `AGENTS.md` prime sur les règles de sécurité, d'outillage et de stack ; ce document prime sur toutes les règles métier, contrats de données et comportements attendus.
>
> **Version :** 2.1 (Self-Driven Ready — Comptes, Groupes, Rotation par blocs, Sécurité appareil, Banque de questions & Mode papier).

---

## 1. Contexte et objectifs

Application web de QCM en direct pour le contrôle continu en amphithéâtre/TD. Le professeur projette les questions au tableau ; les élèves répondent depuis leur téléphone **sans jamais recevoir ni afficher l'énoncé ou le texte des choix**.

**Objectif pédagogique :** Évaluer les élèves en direct avec détection anti-triche par rotation spatiale/couleur, et produire des notes exploitables et exportables pour l'INSA.

---

## 2. Acteurs, authentification et contrôle d'accès

| Rôle | Mécanisme d'authentification | Périmètre d'actions |
| :--- | :--- | :--- |
| **Visiteur anonyme** | Aucun | Accès uniquement à `/` (accueil), `/rejoindre/` et `/accounts/login/`. |
| **Professeur** | Session Django (`django.contrib.auth`, `@login_required`) | CRUD banques de questions/QCM, import/gestion des groupes, création et pilotage des séances, consultation et export des résultats. |
| **Élève** | Identifiant lisible (`code_etudiant`) + Cookie signé `HttpOnly` lié à l'appareil | Rejoint une séance active, consulte son état de polling et soumet ses réponses. |

### Invariants d'accès (`INV-AUTH`)
* **`INV-AUTH-01` :** La page d'accueil (`/`) est publique et n'affiche que deux actions : rejoindre une séance (code de session / QR code) et se connecter (« Espace professeur »).
* **`INV-AUTH-02` :** Toute requête non authentifiée sur les vues professeur (`/prof/...`) redirige vers `/accounts/login/` (`HTTP 302`). Un professeur ne peut accéder qu'aux groupes, QCM et séances dont il est `proprietaire` (sinon `HTTP 403` ou `404`).

---

## 3. Modèle de données canonique (ORM Django)

L'agent doit respecter ces entités et contraintes d'intégrité :

1. **`Groupe`** : `nom` (str), `proprietaire` (FK `User`).
2. **`Student`** : `groupe` (FK `Groupe`), `nom` (str), `prenom` (str), `code_etudiant` (str unique, format `PRENOM-NOMXX` ex. `MARIE-DUP33`, sans PIN), `identifiant_insa` (str nullable/blank, utilisé uniquement pour les exports).
3. **`QuestionSet` (Banque de questions)** : `titre` (str), `proprietaire` (FK `User`).
4. **`Question`** : `question_set` (FK `QuestionSet`), `enonce` (text, supporte KaTeX), `image` (ImageField optionnel), `type_question` (`UNIQUE` | `MULTIPLE`), `facteur_penalite` (Decimal, défaut `0.5`).
5. **`Choice`** : `question` (FK `Question`), `ordre` (int `0..5`, affiché `A..F`), `texte` (str), `est_correct` (bool). Contrainte : **2 à 6 choix** par question ; au moins 1 choix `est_correct=True`.
6. **`Quiz`** : `titre` (str), `proprietaire` (FK `User`), `questions` (M2M `Question` via `QuizQuestion` avec champ `ordre`).
7. **`Session` (Séance)** : `quiz` (FK `Quiz`), `groupe` (FK `Groupe`), `proprietaire` (FK `User`), `code_session` (str unique, 6 caractères alphanumériques majuscules), `statut` (`ATTENTE` | `EN_COURS` | `PAUSE` | `TERMINEE`), `etape_courante_index` (int, base 0), `duree_etape_sec` (int, défaut `30`), `ends_at` (DateTime nullable), `remaining_seconds_on_pause` (int nullable).
8. **`Step` (Étape générée)** : `session` (FK `Session`), `index` (int, base 0), `bloc_index` (int), `questions` (M2M `Question` ordonnées, de 1 à 4 questions).
9. **`Participant`** : `session` (FK `Session`), `student` (FK `Student`), `couleur_base_index` (int), `cookie_appareil` (str nullable, jeton aléatoire signé), `connecte` (bool, défaut `False`), `derniere_activite` (DateTime nullable). Contrainte : `unique_together = ('session', 'student')`.
10. **`Answer` (Réponse)** : `participant` (FK `Participant`), `step` (FK `Step`), `question` (FK `Question`), `choix_selectionnes` (JSONField : liste d'IDs ou lettres `["A"]`), `id_client` (UUID/str unique par soumission), `source` (`APPLI` | `PAPIER`, défaut `APPLI`), `soumis_at` (DateTime). Contrainte : `unique_together = ('participant', 'step', 'question')`.

---

## 4. Machine à états d'une séance et contrôles professeur

### Transitions autorisées de `Session.statut`
* `ATTENTE` $\rightarrow$ `EN_COURS` (Action *Démarrer* : initialise `etape_courante_index = 0`, `ends_at = now + duree_etape_sec`).
* `EN_COURS` $\rightarrow$ `PAUSE` (Action *Pause* : sauvegarde `remaining_seconds_on_pause = max(0, ceil((ends_at - now).total_seconds()))`, met `ends_at = None`).
* `PAUSE` $\rightarrow$ `EN_COURS` (Action *Reprendre* : recalcule `ends_at = now + remaining_seconds_on_pause`, met `remaining_seconds_on_pause = None`).
* `EN_COURS` | `PAUSE` $\rightarrow$ `EN_COURS` (Action *+15s / Ajouter temps* : ajoute $N$ secondes à `ends_at` ou à `remaining_seconds_on_pause`).
* `EN_COURS` | `PAUSE` $\rightarrow$ `EN_COURS` ou `TERMINEE` (Action *Étape suivante* ou expiration automatique lorsque `now >= ends_at` : incrémente `etape_courante_index` ; si dernier index dépassé, passe à `TERMINEE` avec `ends_at = None`).
* `EN_COURS` | `PAUSE` $\rightarrow$ `EN_COURS` (Action *Étape précédente* : décrémente `etape_courante_index` si `> 0` et réinitialise le minuteur de l'étape).

### Répartition automatique : Algorithme de Rotation par Blocs
Soit la liste ordonnée des $N$ questions du `Quiz` ($Q_0, Q_1, \dots, Q_{N-1}$).
1. **Découpage en blocs :** On partitionne les $N$ questions en blocs consécutifs de taille maximale $4$. Soit $B_k$ le $k$-ième bloc contenant $T_k \in \{1, 2, 3, 4\}$ questions ($q_{k,0}, \dots, q_{k,T_k-1}$).
2. **Génération des étapes :** Chaque bloc $B_k$ génère exactement $T_k$ étapes consécutives, d'indice local $r \in \{0, \dots, T_k - 1\}$. Chacune de ces $T_k$ étapes affiche simultanément les $T_k$ questions du bloc $B_k$.
3. **Attribution déterministe couleur / question :**
   * À la création de la séance, chaque participant $p$ reçoit un rang entier $i_p \in \{0, \dots, M-1\}$ (répartition équilibrée modulo 4).
   * Pour une étape d'indice local $r \in \{0, \dots, T_k - 1\}$ appartenant au bloc $B_k$ (de taille $T_k$) :
     $$\text{couleur\_index}(p, r) = (i_p + r) \bmod T_k$$
   * Le participant $p$ répond obligatoirement à la question locale $q_{k, \text{couleur\_index}(p, r)}$ et voit s'afficher sur son téléphone la couleur et le symbole associés à $\text{couleur\_index}(p, r)$.
   * *Propriété garantie (`INV-ROT-01`) :* Sur les $T_k$ étapes du bloc $B_k$, chaque participant répond exactement une fois à chacune des $T_k$ questions du bloc.

---

## 5. Règles côté élève et sécurité appareil (`INV-SEC`)

1. **Verrouillage par appareil (`cookie_appareil` `HttpOnly`) :**
   * À la première connexion valide d'un `Student` sur une `Session`, le serveur génère un jeton aléatoire, l'enregistre dans `Participant.cookie_appareil`, passe `Participant.connecte = True` et dépose un cookie `HttpOnly` (`SameSite=Lax`) sur le navigateur.
   * **Conflit d'appareil :** Si un **autre** navigateur (cookie absent ou différent) tente de se connecter avec le même `code_etudiant` alors que `cookie_appareil` est déjà défini, la connexion est **strictement refusée** (`HTTP 403`, message explicite : *« Identifiant déjà connecté sur un autre appareil. Demandez au professeur de réinitialiser votre accès. »*).
   * **Changement d'élève sur un même appareil :** Si le navigateur possède déjà un cookie lié à un élève A de la même séance et tente de rejoindre en tant qu'élève B, la requête est refusée (`HTTP 403`) tant que l'accès n'est pas réinitialisé.
   * **Réinitialisation professeur :** Depuis la vue Participants, le professeur peut réinitialiser un élève (`cookie_appareil = None`, `connecte = False`), autorisant une nouvelle prise de contrôle.
2. **Soumission et tolérance temporelle :**
   * Une réponse est **définitive** : une seconde soumission pour le même triplet `(participant, step, question)` avec un `id_client` différent est rejetée (`HTTP 409 Conflict`).
   * **Idempotence :** Si la même requête est renvoyée avec le même `id_client` (retry réseau), le serveur renvoie `HTTP 200 OK` sans créer de doublon.
   * **Date limite (`ends_at`) :** Toute réponse reçue lorsque `statut != 'EN_COURS'` ou `now > ends_at` (avec tolérance technique de `0 ms`, cf. ADR 0002) est rejetée (`HTTP 410 Gone` ou `403`).
3. **Reconnexion :** Un élève qui recharge sa page avec le bon cookie retrouve immédiatement son état courant (`étape`, `couleur`, `déjà répondu` ou `en attente`).

---

## 6. Barème et calcul des notes (Fonctions pures dans `qcm/notation.py`)

Le calcul des notes est isolé dans des fonctions Python pures, sans dépendance HTTP :

* **Question à choix unique (`UNIQUE`) :**
  * Réponse exactement égale au choix correct $\rightarrow$ $+1.0$ point.
  * Réponse vide (abstention) $\rightarrow$ $0.0$ point.
  * Réponse fausse $\rightarrow$ $- \text{facteur\_penalite}$ point.
* **Question à choix multiple (`MULTIPLE`) :**
  * Soit $C$ l'ensemble des choix corrects ($|C| \ge 1$) et $S$ l'ensemble des choix cochés par l'élève.
  * Si $S = \emptyset$ (abstention) $\rightarrow$ $0.0$ point.
  * Si $S$ contient au moins un choix faux ($S \setminus C \neq \emptyset$) $\rightarrow$ $- \text{facteur\_penalite}$ point.
  * Sinon ($S \subseteq C$ et $S \neq \emptyset$) $\rightarrow$ $+\frac{|S|}{|C|}$ point (note proportionnelle jusqu'à $+1.0$).
* **Note finale de séance d'un élève :**
  $$\text{Note}_{\text{finale}} = \max\left(0, \sum_{q \in \text{Quiz}} \text{score}(q)\right)$$
  (Également exprimable sur `/20` proportionnellement au nombre total $N$ de questions : $\text{Note}_{/20} = \frac{\text{Note}_{\text{finale}}}{N} \times 20$).

---

## 7. Interfaces, Accessibilité et Contrats Réseau

### Palette et Symboles canoniques (`qcm/couleurs.py`)
| Index | Couleur | Code Hex | Symbole |
| :--- | :--- | :--- | :--- |
| `0` | Bleu | `#1D4ED8` | `●` (Cercle) |
| `1` | Rouge | `#B91C1C` | `▲` (Triangle) |
| `2` | Vert | `#15803D` | `■` (Carré) |
| `3` | Jaune/Or | `#B45309` | `◆` (Losange) |

### Vues et Contrats API essentiels
* **Vue Tableau (`GET /prof/seance/<code_session>/tableau/`) :** Vue plein écran destinée au vidéoprojecteur. Affiche uniquement les 1 à 4 questions de l'étape active (énoncé, image, choix `A..F`, KaTeX), le QR code de connexion (utilisant l'IP LAN réelle du serveur, jamais `localhost` si accessible sur le réseau), le minuteur géant et le compteur de réponses reçues (`X / Y`). **Zéro bouton de pilotage** dans le DOM de cette page (`INV-UI-01`).
* **Vue Pilotage Professeur (`GET /prof/seance/<code_session>/`) :** Contrôles de séance (Démarrer, Pause, Reprendre, +15s, Précédent, Suivant, Terminer) + liste temps réel des participants.
* **Vue Pré-séance (`GET /prof/seance/<code_session>/participants/`) :** Grille de tous les élèves du groupe avec `nom`, `prenom`, `code_etudiant`, indicateur visuel vert dès que `connecte == True`, et bouton de réinitialisation d'appareil.
* **Vue Élève (`GET /seance/<code_session>/`) :** Mobile-first, police `Atkinson Hyperlegible`, contraste WCAG AA, boutons tactiles $\ge 44 \times 44\text{ px}$ affichant uniquement `A, B, C...` avec la couleur et le symbole de l'étape.
* **Endpoint de polling élève (`GET /api/seance/<code_session>/etat/`) :**
  * Retourne uniquement : `statut`, `step_index`, `ends_at`, `couleur_index`, `couleur_hex`, `symbole`, `nb_choix`, `deja_repondu` (bool).
  * **Invariant de confidentialité (`INV-SEC-01`) :** Les clés `enonce`, `texte`, `est_correct` et `reponse` ne doivent **jamais** apparaître dans la réponse JSON ni dans le HTML rendu côté élève (vérifié par test automatisé dédié).
* **Endpoint de réponse élève (`POST /api/seance/<code_session>/repondre/`) :**
  * Payload JSON : `{"step_index": int, "choix": ["A"], "id_client": "uuid"}`.
  * L'écran « Réponse enregistrée » sur le téléphone ne s'affiche qu'après réception d'un statut HTTP `200`. File d'attente `localStorage` côté client pour renvoyer automatiquement avec le même `id_client` en cas de micro-coupure Wi-Fi.
## 7 bis. Design System, UX/UI et Ergonomie (Interdiction de l'interface brute)

L'application ne doit **jamais** exposer une interface HTML non stylisée ni renvoyer le professeur vers le Django Admin brut (`/admin/`) pour les tâches courantes (création de séance, gestion des groupes, consultation des résultats). Toutes les vues métier disposent de leurs propres templates soignés héritant de `templates/qcm/base.html`.

### 1. Identité visuelle et Design Tokens (`static/qcm/app.css`)
Définir obligatoirement un jeu de variables CSS `:root` cohérent sur tout le site :
* **Typographie :** Police principale `Atkinson Hyperlegible` (locale dans `static/qcm/fonts/`), hiérarchie claire (`h1` ≥ 1.75rem, corps `1rem`, line-height `1.5`, chiffres tabulaires `font-variant-numeric: tabular-nums` pour les minuteurs et compteurs).
* **Palette neutre (Fond & Surfaces) :**
  * Fond de page : `#F8FAFC` (gris-bleu très clair, jamais blanc pur aveuglant).
  * Cartes / surfaces : `#FFFFFF` avec bordure subtile `1px solid #E2E8F0`, coins arrondis (`border-radius: 12px`) et ombre portée légère (`0 1px 3px rgba(15, 23, 42, 0.08)`).
  * Texte principal : `#0F172A` ; texte secondaire : `#475569`.
  * Couleur d'accentuation (actions principales prof) : `#2563EB` (hover `#1D4ED8`), danger/reset : `#DC2626`, succès/connecté : `#16A34A`.
* **Composants standardisés :** Boutons avec états `:hover`, `:focus-visible` (anneau de focus net de `2px`) et `:disabled` ; badges de statut colorés (`ATTENTE`, `EN_COURS`, `PAUSE`, `TERMINEE`) ; alertes flash stylisées (`messages` Django) ; formulaires structurés avec labels explicites et messages d'erreur inline.

### 2. Règles UX par contexte d'écran

* **Écran Vidéoprojecteur (`tableau.css` — 16:9 plein écran, 1280×720 à 1920×1080) :**
  * Exploitation de **100 % de la largeur disponible** (`max-width: none`, `width: 100vw`, padding modéré `16px–24px`) : aucun conteneur centré étroit de type blog.
  * **Grille adaptative selon le nombre $T$ de questions de l'étape :**
    * $T = 1$ : 1 carte centrée pleine largeur.
    * $T = 2$ : grille 2 colonnes (`1fr 1fr`).
    * $T = 3$ ou $4$ : grille 2×2 équilibrée (`grid-template-columns: repeat(2, 1fr)`), occupant toute la hauteur restante (`100vh`) sans barre de défilement verticale.
  * Chaque carte question porte une **bande supérieure ou bordure épaisse (`6px`)** de sa couleur canonique + un badge contenant son symbole (`● ▲ ■ ◆`).
  * Bandeau supérieur compact (≤ 12 % de la hauteur) : minuteur géant (≥ `2.5rem`, passage en rouge/pulsation sous 10 s), numéro d'étape (`Étape X / Y`) et barre/compteur de progression des réponses.
* **Espace Professeur (`prof.css` — Desktop / Tablette) :**
  * Barre de navigation claire en haut (Accueil / Mes QCM / Mes Groupes / Déconnexion) avec indication visuelle de la page active.
  * Tableau de bord structuré en cartes claires ; actions destructrices (réinitialiser un appareil, terminer la séance) visuellement distinctes et protégées par confirmation.
  * Écran pré-séance : grille responsive de vignettes élèves passant instantanément du gris (absent) au vert doux `#DCFCE7` + bordure `#16A34A` (connecté) sans rechargement de page.
* **Interface Élève (`eleve.css` — Mobile-first, 360px à 430px) :**
  * Zéro scroll horizontal ; tout le parcours de réponse tient sur un seul écran mobile (`100dvh`).
  * Bandeau supérieur affichant clairement la **couleur + le symbole** assignés à l'étape courante (ex. *« Votre couleur : ● BLEU »*) et le temps restant.
  * Boutons de choix `A, B, C, D...` disposés en grille tactile large (`min-height: 64px`, espacement `12px`), avec retour visuel immédiat à la sélection (bordure épaisse + icône cochée) avant validation.
  * États d'écran explicites et rassurants : *En attente du professeur* (animation légère), *Réponse enregistrée* (icône de validation verte), *Temps écoulé*, *Séance terminée*, et *Hors-ligne / envoi en attente* (bandeau ambre discret).

### 3. Invariants UX/UI vérifiables (`INV-UI`)
* **`INV-UI-01` :** Zéro bouton de pilotage dans le DOM de la vue Tableau (`/tableau/`).
* **`INV-UI-02` :** Chaque page métier charge `app.css` et sa feuille dédiée (`prof.css`, `tableau.css` ou `eleve.css`) ; aucun parcours professeur principal (créer séance, importer groupe, voir résultats) ne redirige vers `/admin/`.
* **`INV-UI-03` :** Sur viewport vidéoprojecteur (`1280×720`) et mobile (`390×844`), aucun débordement horizontal (`document.documentElement.scrollWidth <= window.innerWidth`) et toutes les zones tactiles élèves respectent `≥ 44×44px`.
* **`INV-UI-04` :** Toutes les couleurs de questions sont systématiquement doublées par leur symbole (`● ▲ ■ ◆`) et leur libellé textuel (`aria-label`) pour les daltoniens.
---

## 8. Imports, Exports et Mode Papier

* **Import d'élèves (CSV / JSON) :** Accessible depuis la vue `Groupe` (et commande `manage.py import_participants`). Colonnes/clés attendues : `nom`, `prenom`, `identifiant_insa` (optionnel). Génère automatiquement `code_etudiant` unique sans écraser les élèves existants du groupe.
* **Import de questions (CSV / JSON) :** Accessible depuis la vue `QuestionSet` (et commande `manage.py import_quiz`). Valide la présence de 2 à 6 choix et d'au moins 1 bonne réponse avant insertion transactionnelle.
* **Mode papier (secours) :**
  * Génération d'une feuille d'émargement/réponse imprimable (PDF ou HTML print) listant les questions et les cases `A..F` par élève (`identifiant_insa` / `code_etudiant`).
  * Formulaire professeur de saisie papier (`source='PAPIER'`) permettant de renseigner les réponses d'un élève n'ayant pas pu utiliser son téléphone.
  * **Règle de fusion (`INV-PAP-01`) :** Si une réponse existe déjà avec `source='APPLI'` pour un `(participant, question)`, elle n'est **jamais** écrasée par une saisie `PAPIER` (`l'application prime toujours`).
* **Exports des résultats :** Téléchargement CSV (UTF-8 avec BOM pour Excel) incluant `identifiant_insa`, `code_etudiant`, `nom`, `prenom`, `note_brute`, `note_sur_20`, et le détail du score par question.

---

## 9. Critères de validation globale (Oracles automatiques)

Aucune fonctionnalité n'est considérée comme terminée tant que :
1. `uv run ruff check .` retourne `0`.
2. `uv run pytest -q` retourne `0` et couvre explicitement tous les invariants `INV-AUTH-*`, `INV-ROT-01`, `INV-SEC-*`, `INV-UI-01` et `INV-PAP-01`.
3. Aucune migration Django n'est manquante (`uv run python manage.py makemigrations --check --dry-run`).
4. Si Playwright est installé, un test smoke visuel (`qcm/tests/test_ui_layout.py`) vérifie l'absence d'erreur console JS, l'absence de débordement horizontal (`INV-UI-03`) en `1280×720` (Tableau) et `390×844` (Élève), ainsi que le chargement effectif des feuilles CSS (`INV-UI-02`).