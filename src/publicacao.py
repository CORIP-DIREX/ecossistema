"""Publicação: pull antes de gerar, commit só de `docs/dados/`, `pull --rebase` e `push`.

O botão do painel (GitHub Actions) e o agendamento local publicam no mesmo repositório. Por isso o flow
sincroniza ANTES de gerar os dados; se ainda assim houver conflito em `docs/dados/` (alguém publicou
durante a geração), fica a versão recém-gerada. Um rebase que falha é sempre desfeito.

ATENÇÃO: faz push na branch atual de verdade. Só é usada por `main.py` sem `--sem-publicar`.
"""
import os
import subprocess
from datetime import datetime
from pathlib import Path

from prefect import task

from src import config

PASTA_GERADA = "docs/dados/"  # tudo aqui é saída do pipeline: pode ser sobrescrito


def _git(*args: str) -> str:
    # GIT_EDITOR=true: `rebase --continue` não pode abrir editor
    r = subprocess.run(["git", *args], cwd=config.BASE_DIR, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "GIT_EDITOR": "true"})
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} falhou: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def _rebase_em_andamento() -> bool:
    return any((Path(config.BASE_DIR) / _git("rev-parse", "--git-path", nome)).exists()
               for nome in ("rebase-merge", "rebase-apply"))


def _branch_atual() -> str:
    """Branch em que se pode publicar. Recusa repositório no meio de um rebase ou com HEAD solto."""
    try:
        _git("rev-parse", "--is-inside-work-tree")
    except RuntimeError as erro:
        raise RuntimeError("A pasta do projeto não é um repositório git; nada foi publicado.") from erro
    if _rebase_em_andamento():
        raise RuntimeError("Há um rebase pela metade no repositório; nada foi publicado. "
                           "Resolva com `git rebase --abort` (ou --continue) e rode de novo.")
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        raise RuntimeError("O repositório não está em uma branch (HEAD solto); nada foi publicado.")
    return branch


def _pull(branch: str) -> None:
    """`pull --rebase`. Resolve sozinho só conflitos em docs/dados/; no resto, desfaz e falha."""
    try:
        _git("pull", "--rebase", "--autostash", "origin", branch)
        return
    except RuntimeError as erro:
        if not _rebase_em_andamento():
            raise
        falha = erro
    try:
        while _rebase_em_andamento():
            conflitos = _git("diff", "--name-only", "--diff-filter=U").splitlines()
            if not conflitos or not all(c.startswith(PASTA_GERADA) for c in conflitos):
                raise falha
            print(f"Conflito em dados gerados ({len(conflitos)} arquivo(s)): mantendo a versão nova.")
            # no rebase, "theirs" é o commit local sendo reaplicado, ou seja, os dados recém-gerados
            _git("checkout", "--theirs", "--", *conflitos)
            _git("add", "--", *conflitos)
            try:
                _git("rebase", "--continue")
            except RuntimeError:
                if not _rebase_em_andamento():
                    raise
    except RuntimeError:
        if _rebase_em_andamento():
            _git("rebase", "--abort")
        raise


def _commits_a_frente(branch: str) -> int:
    """Commits locais que o remoto ainda não tem. Sem `origin/<branch>`, assume 1 (publicar)."""
    r = subprocess.run(["git", "rev-list", "--count", f"origin/{branch}..HEAD"],
                       cwd=config.BASE_DIR, capture_output=True, text=True)
    return int(r.stdout.strip()) if r.returncode == 0 else 1


@task(name="Sincronizar repositório", retries=2, retry_delay_seconds=[30, 120], log_prints=True)
def sincronizar_repositorio() -> None:
    """Traz o que o remoto publicou (ex.: pelo botão do painel) antes de gerar os dados."""
    branch = _branch_atual()
    # sobras de testes com --sem-publicar em docs/dados/ atrapalhariam o pull; serão geradas de novo
    _git("checkout", "HEAD", "--", PASTA_GERADA)
    _git("clean", "-fdq", "--", PASTA_GERADA)
    _pull(branch)


@task(name="Publicar dados via git", retries=2, retry_delay_seconds=[30, 120], log_prints=True)
def publicar_dados_git() -> bool:
    """Devolve True se houve commit/push; False se não havia mudança em docs/dados/."""
    branch = _branch_atual()
    _git("add", "-A", "--", "docs/dados")  # -A: inclui partições removidas
    sem_mudanca = subprocess.run(["git", "diff", "--cached", "--quiet", "--", "docs/dados"],
                                 cwd=config.BASE_DIR).returncode == 0
    if not sem_mudanca:
        _git("commit", "-m", f"chore: atualiza dados da extração ({datetime.now():%Y-%m-%d %H:%M})",
             "--", "docs/dados")
    if sem_mudanca and _commits_a_frente(branch) == 0:
        print("Sem mudanças em docs/dados/ e sem commits pendentes; nada a publicar.")
        return False
    _pull(branch)
    _git("push", "origin", branch)
    print("Dados publicados.")
    return True
