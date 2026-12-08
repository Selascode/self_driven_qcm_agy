#!/usr/bin/env python3
"""
ralph_loop.py — Orchestrateur Zero-Touch (TDD from scratch) résilient aux versions d'OpenHands CLI.

Fonctionnalités :
- Auto-détection des flags supportés par la version locale d'OpenHands CLI via `--help`
- Injection des variables d'environnement LLM_* (standard OpenHands récent) + escape hatch `--cmd-template`
- Verrou anti-triche TDD : autorise les nouveaux tests, interdit toute modif des tests déjà commités
- Oracles déterministes : intégrité fichiers protégés, ruff, makemigrations --check, pytest (code != 5)
- Gestion des formats TASKS.json liste `[...]` ou objet `{"tasks": [...]}`
- Tir à blanc par ticket (`--max-tasks 1` ou `--task-id T01`) et diagnostic CLI (`--check-cli`)
"""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

# Configuration par défaut (surchargeable par variables d'environnement ou options CLI)
DEFAULT_MODEL = os.getenv("LLM_MODEL", "deepseek/deepseek-chat")
DEFAULT_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
DEFAULT_AGENT_BIN = os.getenv("OPENHANDS_BIN", "openhands")

TASKS_FILE = Path("TASKS.json")
JOURNAL_FILE = Path("JOURNAL.md")
PROTECTED_TEST_PREFIX = "qcm/tests/"
PROTECTED_EXACT_FILES = {"AGENTS.md", "docs/SPEC.md", "ralph_loop.py", ".env"}
# Fichiers produits par l'orchestrateur : ignorés localement (.git/info/exclude) pour ne
# jamais être commités ni effacés par `git clean -fd`, sans toucher au .gitignore suivi.
LOCAL_EXCLUDES = [".ralph_last_error_*.log", "ralph_run.log"]


def run_cmd(
    cmd: list[str],
    timeout: int | None = None,
    check: bool = False,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Exécute une commande système et capture stdout/stderr."""
    return subprocess.run(
        cmd,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=check,
        env=env,
    )


def resolve_api_key(explicit_key: str | None = None) -> str:
    """Résout la clé API depuis l'argument CLI ou les variables d'environnement usuelles."""
    if explicit_key:
        return explicit_key
    for var in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "INSA_API_KEY", "OPENAI_API_KEY"):
        val = os.getenv(var, "").strip()
        if val:
            return val
    return ""


def ensure_clean_git() -> None:
    """Vérifie la présence d'un commit initial HEAD et un arbre Git propre."""
    head = run_cmd(["git", "rev-parse", "--verify", "HEAD"])
    if head.returncode != 0:
        raise RuntimeError(
            "Aucun commit Git (HEAD) détecté. Créez d'abord le commit initial :\n"
            '  git add -A && git commit -m "chore: bootstrap self-driven workspace"'
        )
    res = run_cmd(["git", "status", "--porcelain"])
    if res.returncode != 0:
        raise RuntimeError(f"Erreur git status : {res.stderr.strip()}")
    if res.stdout.strip():
        raise RuntimeError(
            "Le dépôt Git contient des modifications non commitées. "
            "Faites un commit ou un stash avant de lancer ralph_loop.py."
        )


def git_head_sha() -> str:
    """SHA du commit courant : point d'ancrage avant chaque session de l'agent."""
    return run_cmd(["git", "rev-parse", "HEAD"], check=True).stdout.strip()


def git_current_branch() -> str:
    return run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], check=True).stdout.strip()


def ensure_local_excludes() -> None:
    """Ajoute les fichiers de log de l'orchestrateur à .git/info/exclude (local, non commité)."""
    exclude_path = Path(run_cmd(["git", "rev-parse", "--git-path", "info/exclude"], check=True).stdout.strip())
    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    current = exclude_path.read_text(encoding="utf-8") if exclude_path.exists() else ""
    missing = [p for p in LOCAL_EXCLUDES if p not in current.splitlines()]
    if missing:
        with exclude_path.open("a", encoding="utf-8") as f:
            f.write("\n# ralph_loop.py\n" + "\n".join(missing) + "\n")


def git_reset_hard(base_sha: str, branch: str) -> None:
    """
    Restaure l'état d'avant la session de l'agent, même si celui-ci a commité,
    changé de branche ou créé des fichiers (préserve .venv et .env via .gitignore).
    """
    print(f"  [GIT] Restauration propre sur {base_sha[:8]} (branche {branch})...")
    run_cmd(["git", "checkout", "-f", branch], check=True)
    run_cmd(["git", "reset", "--hard", base_sha], check=True)
    run_cmd(["git", "clean", "-fd"], check=True)


def git_commit_squashed(base_sha: str, message: str) -> None:
    """Fusionne tout le travail de la session (commits de l'agent compris) en un seul commit."""
    run_cmd(["git", "reset", "--soft", base_sha], check=True)
    run_cmd(["git", "add", "-A"], check=True)
    run_cmd(["git", "commit", "-m", message], check=True)


def git_push_if_requested(enabled: bool) -> None:
    """Pousse la branche courante si --push est actif (échec non bloquant)."""
    if not enabled:
        return
    res = run_cmd(["git", "push", "-u", "origin", "HEAD"])
    if res.returncode == 0:
        print("  [GIT] Push effectué.")
    else:
        print(f"  [GIT] Push échoué (non bloquant) : {res.stderr.strip()[:300]}")


def reset_failed_tasks(tasks: list[dict], wrapper: dict | None) -> int:
    """Remet les tâches 'failed' en 'pending' et commite ce changement."""
    count = 0
    for t in tasks:
        if t.get("status") == "failed":
            t["status"] = "pending"
            count += 1
    if count:
        save_tasks_container(tasks, wrapper)
        run_cmd(["git", "add", str(TASKS_FILE)], check=True)
        run_cmd(["git", "commit", "-m", f"chore(auto): retry {count} failed task(s)"], check=True)
    return count


def check_protected_files_untouched(base_sha: str, branch: str) -> tuple[bool, list[str]]:
    """
    Verrou anti-triche TDD from scratch :
    - Autorise la CRÉATION de nouveaux fichiers dans qcm/tests/ pour le ticket en cours.
    - Interdit toute MODIFICATION ou SUPPRESSION d'un fichier déjà commité dans qcm/tests/.
    - Interdit toute modification de AGENTS.md, docs/SPEC.md, ralph_loop.py et .env.
    La comparaison se fait contre le commit d'avant la session (base_sha) et non HEAD :
    un commit fait par l'agent ne peut donc pas masquer une modification interdite.
    """
    violations: list[str] = []

    # 0. L'agent ne doit pas avoir changé de branche
    if git_current_branch() != branch:
        violations.append(f"changement de branche interdit (attendu : {branch})")

    # 0 bis. base_sha doit rester un ancêtre de HEAD (pas de réécriture d'historique)
    if run_cmd(["git", "merge-base", "--is-ancestor", base_sha, "HEAD"]).returncode != 0:
        violations.append("historique Git réécrit (reset/rebase/amend) par l'agent")

    # 1. Fichiers déjà suivis dans base_sha et modifiés/supprimés (commits de l'agent, working tree ou index)
    diff_wt = run_cmd(["git", "diff", "--name-only", base_sha]).stdout.splitlines()
    diff_idx = run_cmd(["git", "diff", "--cached", "--name-only", base_sha]).stdout.splitlines()
    changed_committed = set(diff_wt + diff_idx)

    tracked_at_base = set(run_cmd(["git", "ls-tree", "-r", "--name-only", base_sha]).stdout.splitlines())

    for path in sorted(changed_committed):
        if path.startswith(PROTECTED_TEST_PREFIX) and path in tracked_at_base:
            violations.append(f"test déjà commité modifié/supprimé : {path}")
        elif path in PROTECTED_EXACT_FILES:
            violations.append(f"fichier de gouvernance modifié : {path}")

    # 2. Vérifier qu'un fichier .env n'a pas été créé/modifié hors gitignore
    untracked = run_cmd(["git", "ls-files", "--others", "--exclude-standard"]).stdout.splitlines()
    for path in untracked:
        if path in PROTECTED_EXACT_FILES:
            violations.append(f"fichier protégé créé : {path}")

    return (len(violations) == 0, violations)


def detect_openhands_capabilities(agent_bin: str) -> dict:
    """Inspecte `<agent_bin> --version` et `--help` pour s'adapter aux changements de CLI."""
    resolved = shutil.which(agent_bin)
    if not resolved:
        raise FileNotFoundError(
            f"Binaire '{agent_bin}' introuvable dans le PATH. "
            "Vérifiez votre installation (ex. `uv tool list`) ou passez --agent-bin / --cmd-template."
        )

    ver_res = run_cmd([resolved, "--version"])
    version = (ver_res.stdout or ver_res.stderr).strip().splitlines()[0] if (ver_res.stdout or ver_res.stderr) else "inconnue"

    help_res = run_cmd([resolved, "--help"])
    help_text = f"{help_res.stdout}\n{help_res.stderr}"

    return {
        "bin": resolved,
        "version": version,
        "has_headless": "--headless" in help_text,
        "has_override_envs": "--override-with-envs" in help_text,
        "has_always_approve": "--always-approve" in help_text,
        "has_exit_no_confirm": "--exit-without-confirmation" in help_text,
        "has_file": ("--file" in help_text) or ("-f " in help_text) or ("-f," in help_text),
        "has_task": ("--task" in help_text) or ("-t " in help_text) or ("-t," in help_text),
        "has_max_iterations": "--max-iterations" in help_text,
        "has_model": "--model" in help_text,
        "has_base_url": "--base-url" in help_text,
        "has_api_key": "--api-key" in help_text,
    }


def build_agent_command(
    caps: dict | None,
    cmd_template: str | None,
    prompt_file: Path,
    prompt_text: str,
    model: str,
    base_url: str,
    api_key: str,
    max_iterations: int,
) -> tuple[list[str], dict[str, str]]:
    """Construit la commande d'exécution et l'environnement compatible avec OpenHands récent et ancien."""
    env = os.environ.copy()
    # Variables d'environnement standard lues par OpenHands CLI / SDK / LiteLLM
    env["LLM_MODEL"] = model
    if base_url:
        env["LLM_BASE_URL"] = base_url
    if api_key:
        env["LLM_API_KEY"] = api_key
        env.setdefault("DEEPSEEK_API_KEY", api_key)
        env.setdefault("OPENAI_API_KEY", api_key)
    env["AGENT_MAX_ITERATIONS"] = str(max_iterations)

    if cmd_template:
        rendered = cmd_template.format(
            prompt_file=str(prompt_file),
            prompt=prompt_text,
            model=model,
            base_url=base_url,
            max_iterations=max_iterations,
        )
        return shlex.split(rendered), env

    assert caps is not None
    cmd = [caps["bin"]]

    if caps["has_headless"]:
        cmd.append("--headless")
    if caps["has_override_envs"]:
        cmd.append("--override-with-envs")
    if caps["has_always_approve"]:
        cmd.append("--always-approve")
    elif caps["has_exit_no_confirm"]:
        cmd.append("--exit-without-confirmation")

    # Compatibilité anciennes versions CLI qui acceptaient encore ces flags directement
    if caps["has_model"] and not caps["has_override_envs"]:
        cmd.extend(["--model", model])
    if caps["has_base_url"] and base_url and not caps["has_override_envs"]:
        cmd.extend(["--base-url", base_url])
    if caps["has_api_key"] and api_key and not caps["has_override_envs"]:
        cmd.extend(["--api-key", api_key])
    if caps["has_max_iterations"]:
        cmd.extend(["--max-iterations", str(max_iterations)])

    # Passage du prompt : fichier temporaire privilégié (évite les troncatures/échappements)
    if caps["has_file"]:
        cmd.extend(["--file", str(prompt_file)])
    elif caps["has_task"]:
        cmd.extend(["--task", prompt_text])
    else:
        cmd.append(prompt_text)

    return cmd, env


def build_worker_prompt(task: dict, last_error: str | None = None) -> str:
    """Construit le prompt déterministe injecté dans chaque session fraîche."""
    invariants = task.get("invariants") or task.get("adr_refs") or []
    inv_str = ", ".join(invariants) if invariants else "aucun invariant spécifique"
    test_cmd = task.get("test_command", "uv run pytest -q")

    retry_block = ""
    if last_error:
        retry_block = f"""
IMPORTANT — La tentative précédente a échoué (le dépôt a été réinitialisé sur HEAD).
Voici l'erreur exacte renvoyée par les oracles afin de ne pas la reproduire :
```text
{last_error[:1500]}
```
"""

    return f"""Tu es un développeur logiciel autonome opérant sans supervision humaine (mode Zero-Touch).

Lis impérativement dans cet ordre avant d'agir :
1. `AGENTS.md` (règles, stack et interdits)
2. `docs/SPEC.md` (contrat fonctionnel, modèles, API et Design System)
3. `JOURNAL.md` (état actuel de l'avancement)

Mission unique pour cette session — Tâche [{task['id']}] : {task['title']}
Invariants à garantir : {inv_str}
Spécification de la tâche :
{task['description']}
{retry_block}
Règles strictes :
- Implémente uniquement la tâche [{task['id']}], puis arrête-toi.
- Approche TDD : écris ou complète le fichier de test prévu pour cette tâche dans `{PROTECTED_TEST_PREFIX}`.
- INTERDICTION ABSOLUE de modifier ou supprimer un fichier de test déjà commité dans `{PROTECTED_TEST_PREFIX}`, ni `AGENTS.md`, `docs/SPEC.md`, `ralph_loop.py` ou `.env`.
- Git est entièrement géré par l'orchestrateur : n'exécute AUCUNE commande git qui modifie le dépôt (commit, push, reset, checkout, branch, rebase, stash). Laisse simplement tes fichiers dans le working tree.
- Valide ton travail avant de conclure avec :
  1. `{test_cmd}` (doit exécuter au moins 1 test et réussir)
  2. `uv run ruff check .`
  3. `uv run pytest -q`
  4. `uv run python manage.py makemigrations --check --dry-run` (dès que `manage.py` existe)
- Ajoute une courte entrée datée dans `JOURNAL.md` résumant les fichiers créés/modifiés, puis termine immédiatement.
"""


def run_agent_session(
    caps: dict | None,
    cmd_template: str | None,
    prompt_text: str,
    model: str,
    base_url: str,
    api_key: str,
    max_iterations: int,
    timeout_sec: int,
) -> tuple[bool, str]:
    """Exécute une session fraîche de l'agent avec un fichier de prompt hors dépôt."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", prefix="ralph_prompt_", delete=False, encoding="utf-8") as tmp:
        tmp.write(prompt_text)
        prompt_file = Path(tmp.name)

    try:
        cmd, env = build_agent_command(
            caps=caps,
            cmd_template=cmd_template,
            prompt_file=prompt_file,
            prompt_text=prompt_text,
            model=model,
            base_url=base_url,
            api_key=api_key,
            max_iterations=max_iterations,
        )
        res = run_cmd(cmd, timeout=timeout_sec, env=env)
        logs = f"CMD: {' '.join(cmd[:6])} ...\nEXIT: {res.returncode}\nSTDOUT:\n{res.stdout[-2500:]}\nSTDERR:\n{res.stderr[-2500:]}"
        return (res.returncode == 0), logs
    except subprocess.TimeoutExpired:
        return False, f"Timeout dépassé ({timeout_sec}s) lors de l'exécution de l'agent."
    finally:
        prompt_file.unlink(missing_ok=True)


def run_oracles(task_test_cmd: str, base_sha: str, branch: str) -> tuple[bool, str]:
    """Exécute les oracles déterministes dans l'ordre le plus rapide vers le plus large."""
    # 1. Intégrité Git, des tests déjà commités et des fichiers de gouvernance
    ok_prot, violations = check_protected_files_untouched(base_sha, branch)
    if not ok_prot:
        return False, "Violation de sécurité / anti-triche :\n- " + "\n- ".join(violations)

    # 2. Linter ruff
    ruff_res = run_cmd(["uv", "run", "ruff", "check", "."])
    if ruff_res.returncode != 0:
        return False, f"Échec ruff :\n{ruff_res.stdout}\n{ruff_res.stderr}"

    # 3. Cohérence des migrations Django (dès que manage.py existe)
    if Path("manage.py").exists():
        mig_res = run_cmd(["uv", "run", "python", "manage.py", "makemigrations", "--check", "--dry-run"])
        if mig_res.returncode != 0:
            return False, f"Migrations Django manquantes ou incohérentes :\n{mig_res.stdout}\n{mig_res.stderr}"

    # 4. Commande de test spécifique au ticket
    if task_test_cmd:
        spec_res = run_cmd(["bash", "-lc", task_test_cmd])
        if spec_res.returncode == 5:
            return False, f"Échec oracle : aucun test collecté par `{task_test_cmd}` (pytest code 5)."
        if spec_res.returncode != 0:
            return False, f"Échec test ciblé (`{task_test_cmd}`) :\n{spec_res.stdout}\n{spec_res.stderr}"

    # 5. Suite complète de non-régression pytest
    has_tests = any(Path(PROTECTED_TEST_PREFIX).glob("test_*.py")) if Path(PROTECTED_TEST_PREFIX).exists() else False
    pytest_res = run_cmd(["uv", "run", "pytest", "-q"])
    if pytest_res.returncode == 5 and has_tests:
        return False, "Échec oracle : des fichiers test_*.py existent mais aucun test n'a été collecté."
    if pytest_res.returncode not in (0, 5):
        return False, f"Échec suite globale pytest :\n{pytest_res.stdout}\n{pytest_res.stderr}"

    return True, "Tous les oracles (anti-triche, ruff, migrations, pytest) sont au vert."


def load_tasks_container() -> tuple[list[dict], dict | None]:
    """Supporte TASKS.json au format `[...]` ou `{"tasks": [...]}`."""
    if not TASKS_FILE.exists():
        raise FileNotFoundError(f"Fichier introuvable : {TASKS_FILE}")
    raw = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return raw, None
    if isinstance(raw, dict) and isinstance(raw.get("tasks"), list):
        return raw["tasks"], raw
    raise ValueError("Format TASKS.json invalide : liste JSON ou objet {'tasks': [...]} attendu.")


def save_tasks_container(tasks: list[dict], wrapper: dict | None) -> None:
    payload = wrapper if wrapper is not None else tasks
    if wrapper is not None:
        wrapper["tasks"] = tasks
    TASKS_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def append_journal(entry: str) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with JOURNAL_FILE.open("a", encoding="utf-8") as f:
        f.write(f"\n- [{timestamp}] {entry}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Orchestrateur Zero-Touch résilient pour OpenHands CLI.")
    parser.add_argument("--agent-bin", default=DEFAULT_AGENT_BIN, help="Nom/chemin du binaire agent (défaut: openhands)")
    parser.add_argument(
        "--cmd-template",
        default=os.getenv("RALPH_CMD_TEMPLATE"),
        help="Commande personnalisée si la CLI change, ex: 'openhands --headless --override-with-envs -f {prompt_file}'",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Identifiant du modèle LiteLLM (ex: deepseek/deepseek-chat)")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Endpoint OpenAI-compatible (ex: https://iti-llm.insa-rouen.fr/v1)")
    parser.add_argument("--api-key", default=None, help="Clé API (sinon lue depuis LLM_API_KEY / DEEPSEEK_API_KEY / INSA_API_KEY)")
    parser.add_argument("--max-iterations", type=int, default=30, help="Plafond d'itérations par tentative")
    parser.add_argument("--max-retries", type=int, default=2, help="Tentatives max par tâche")
    parser.add_argument("--max-tasks", type=int, default=0, help="Nombre max de tâches à traiter (0 = toutes, 1 = tir à blanc)")
    parser.add_argument("--task-id", default=None, help="Cibler une seule tâche précise (ex: T01)")
    parser.add_argument("--timeout", type=int, default=600, help="Timeout en secondes par tentative")
    parser.add_argument("--continue-on-error", action="store_true", help="Continuer malgré l'échec d'une tâche")
    parser.add_argument("--check-cli", action="store_true", help="Inspecter OpenHands CLI et afficher la commande générée sans exécuter")
    parser.add_argument("--retry-failed", action="store_true", help="Remettre automatiquement les tâches 'failed' en 'pending' au démarrage")
    parser.add_argument("--push", action="store_true", help="Faire un git push après chaque commit (échec non bloquant)")
    args = parser.parse_args()

    caps = None if args.cmd_template else detect_openhands_capabilities(args.agent_bin)

    if args.check_cli:
        print("=== Diagnostic CLI Agent ===")
        if caps:
            for k, v in caps.items():
                print(f"  {k}: {v}")
        cmd, _ = build_agent_command(
            caps=caps,
            cmd_template=args.cmd_template,
            prompt_file=Path("/tmp/ralph_prompt_demo.md"),
            prompt_text="<PROMPT>",
            model=args.model,
            base_url=args.base_url,
            api_key="***",
            max_iterations=args.max_iterations,
        )
        print("\nCommande qui sera exécutée :")
        print(" ", " ".join(cmd))
        print(f"Variables env : LLM_MODEL={args.model} | LLM_BASE_URL={args.base_url}")
        return 0

    api_key = resolve_api_key(args.api_key)
    if not api_key:
        print(
            "Erreur : aucune clé API trouvée. Exportez LLM_API_KEY, DEEPSEEK_API_KEY ou INSA_API_KEY.",
            file=sys.stderr,
        )
        return 1

    ensure_local_excludes()
    ensure_clean_git()
    branch = git_current_branch()
    if branch == "HEAD":
        print("Erreur : HEAD détaché. Placez-vous sur une branche (ex. `git switch main`).", file=sys.stderr)
        return 1
    tasks, wrapper = load_tasks_container()

    if args.retry_failed:
        n = reset_failed_tasks(tasks, wrapper)
        if n:
            print(f"{n} tâche(s) 'failed' remise(s) en 'pending'.")

    targets = [
        t for t in tasks
        if t.get("status") == "pending" and (args.task_id is None or t.get("id") == args.task_id)
    ]
    if not targets:
        print("Aucune tâche 'pending' correspondante dans TASKS.json.")
        return 0

    print(f"=== Démarrage Ralph Loop : {len(targets)} tâche(s) éligible(s) ===")
    if caps:
        print(f"Agent : {caps['bin']} ({caps['version']})")
    else:
        print(f"Agent (template) : {args.cmd_template}")
    print(f"Modèle : {args.model} | Endpoint : {args.base_url}\n")

    processed = 0
    for task in tasks:
        if task.get("status") != "pending":
            continue
        if args.task_id is not None and task.get("id") != args.task_id:
            continue
        if args.max_tasks > 0 and processed >= args.max_tasks:
            break

        tid = task["id"]
        title = task["title"]
        print(f"\n>>> [{tid}] {title}")
        task_succeeded = False
        last_error: str | None = None
        base_sha = git_head_sha()

        for attempt in range(1, args.max_retries + 1):
            print(f"  -> Tentative {attempt}/{args.max_retries}...")
            prompt = build_worker_prompt(task, last_error=last_error)
            start_t = time.time()

            _, agent_logs = run_agent_session(
                caps=caps,
                cmd_template=args.cmd_template,
                prompt_text=prompt,
                model=args.model,
                base_url=args.base_url,
                api_key=api_key,
                max_iterations=args.max_iterations,
                timeout_sec=args.timeout,
            )

            ok, oracle_msg = run_oracles(task.get("test_command", ""), base_sha, branch)
            elapsed = round(time.time() - start_t, 1)

            if ok:
                print(f"  [OK] {oracle_msg} ({elapsed}s)")
                task["status"] = "done"
                save_tasks_container(tasks, wrapper)
                append_journal(f"[{tid}] {title} — Validé automatiquement ({elapsed}s).")

                git_commit_squashed(base_sha, f"feat(auto): [{tid}] {title}")
                print(f"  [GIT] Commit créé : feat(auto): [{tid}] {title}")
                git_push_if_requested(args.push)
                task_succeeded = True
                break

            print(f"  [ÉCHEC] ({elapsed}s) {oracle_msg}")
            last_error = oracle_msg
            git_reset_hard(base_sha, branch)
            if attempt == args.max_retries:
                Path(f".ralph_last_error_{tid}.log").write_text(
                    f"{oracle_msg}\n\n{agent_logs}", encoding="utf-8"
                )

        processed += 1

        if not task_succeeded:
            task["status"] = "failed"
            save_tasks_container(tasks, wrapper)
            append_journal(f"[{tid}] {title} — ÉCHEC après {args.max_retries} tentative(s).")
            run_cmd(["git", "add", str(TASKS_FILE), str(JOURNAL_FILE)], check=True)
            run_cmd(["git", "commit", "-m", f"chore(auto): mark [{tid}] as failed"], check=True)
            git_push_if_requested(args.push)

            if not args.continue_on_error:
                print(f"\nArrêt de la boucle suite à l'échec de [{tid}]. Log : .ralph_last_error_{tid}.log")
                return 1

    print(f"\n=== Ralph Loop terminé ({processed} tâche(s) traitée(s)) ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())