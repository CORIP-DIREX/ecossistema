"""Publicação em repositórios git temporários: nada aqui toca o repositório do projeto."""
import subprocess

import pytest

from src import config, publicacao


def git(pasta, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=pasta,
                          check=True, capture_output=True, text=True).stdout.strip()


def escrever(pasta, caminho, texto):
    arquivo = pasta / caminho
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(texto, encoding="utf-8")


def commit(pasta, caminho, texto):
    escrever(pasta, caminho, texto)
    git(pasta, "add", "-A")
    git(pasta, "commit", "-qm", "c")


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """(local, outro): dois clones do mesmo remoto. `outro` faz o papel do botão do painel."""
    for var in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(var, "t")
    for var in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(var, "t@t")
    remoto, local, outro = tmp_path / "remoto.git", tmp_path / "local", tmp_path / "outro"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remoto))
    git(tmp_path, "clone", "-q", str(remoto), str(local))
    git(local, "checkout", "-qB", "main")
    escrever(local, "codigo.py", "a\n")
    commit(local, "docs/dados/manifest.json", "0\n")
    git(local, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(remoto), str(outro))
    monkeypatch.setattr(config, "BASE_DIR", local)
    return local, outro


def publicar_pelo_outro(outro, caminho, texto):
    commit(outro, caminho, texto)
    git(outro, "push", "-q", "origin", "main")


def test_sincronizar_traz_o_remoto_e_descarta_sobras_de_teste(repos):
    local, outro = repos
    publicar_pelo_outro(outro, "docs/dados/manifest.json", "botao\n")
    escrever(local, "docs/dados/manifest.json", "teste local\n")
    publicacao.sincronizar_repositorio.fn()
    assert (local / "docs/dados/manifest.json").read_text() == "botao\n"


def test_conflito_em_dados_fica_com_a_versao_nova(repos):
    local, outro = repos
    publicar_pelo_outro(outro, "docs/dados/manifest.json", "botao\n")  # publicou durante a geração
    escrever(local, "docs/dados/manifest.json", "nova\n")
    assert publicacao.publicar_dados_git.fn() is True
    git(outro, "pull", "-q")
    assert (outro / "docs/dados/manifest.json").read_text() == "nova\n"
    assert not publicacao._rebase_em_andamento()


def test_conflito_em_codigo_desfaz_o_rebase(repos):
    local, outro = repos
    publicar_pelo_outro(outro, "codigo.py", "remoto\n")
    commit(local, "codigo.py", "local\n")
    with pytest.raises(RuntimeError):
        publicacao.publicar_dados_git.fn()
    assert not publicacao._rebase_em_andamento()
    assert git(local, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert (local / "codigo.py").read_text() == "local\n"


def test_recusa_rebase_pela_metade(repos):
    local, _ = repos
    (local / ".git" / "rebase-merge").mkdir()
    with pytest.raises(RuntimeError, match="rebase pela metade"):
        publicacao.publicar_dados_git.fn()
