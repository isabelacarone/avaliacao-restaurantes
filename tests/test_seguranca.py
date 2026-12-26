"""Testes das falhas de segurança: contas de exemplo, CSRF e nome malicioso."""

import html
import re

import pytest

from app import _trancar_contas_de_exemplo, db, em_producao
from app.models import Avaliacao, Favorito, Usuario

NOME_MALICIOSO = "x'+alert(1)+'"


@pytest.fixture()
def com_csrf(app, cliente_logado):
    """Cliente já logado, com a proteção CSRF ligada como em produção."""
    app.config["WTF_CSRF_ENABLED"] = True
    yield cliente_logado
    app.config["WTF_CSRF_ENABLED"] = False


def _token(pagina: str) -> str:
    return re.search(r'name="csrf_token"[^>]*value="([^"]+)"', pagina)[1]


# --- contas de exemplo ------------------------------------------------------


@pytest.mark.parametrize(
    ("variavel", "valor"), [("FLASK_ENV", "production"), ("RENDER", "true")]
)
def test_em_producao(monkeypatch, variavel, valor):
    monkeypatch.delenv("FLASK_ENV", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    assert not em_producao()
    monkeypatch.setenv(variavel, valor)
    assert em_producao()


def test_trancar_troca_so_a_senha_publica_das_contas_de_exemplo(app_ctx):
    contas = {
        "ana@example.com": "senha123",
        "bruno@example.com": "outra-senha",
        "pessoa@gmail.com": "senha123",
    }
    for email, senha in contas.items():
        usuario = Usuario(nome="Conta", email=email)
        usuario.set_senha(senha)
        db.session.add(usuario)
    db.session.commit()

    _trancar_contas_de_exemplo()

    entra = {
        email: Usuario.query.filter_by(email=email).one().check_senha(senha)
        for email, senha in contas.items()
    }
    assert entra == {
        "ana@example.com": False,
        "bruno@example.com": True,
        "pessoa@gmail.com": True,
    }


# --- CSRF -------------------------------------------------------------------


def test_excluir_avaliacao_sem_token_e_recusado(com_csrf, avaliacao):
    com_csrf.post(f"/avaliacoes/{avaliacao.id}/excluir")
    assert Avaliacao.query.count() == 1


def test_favoritar_sem_token_e_recusado(com_csrf, restaurante):
    com_csrf.post(f"/favoritos/{restaurante.id}/adicionar")
    assert Favorito.query.count() == 0


def test_excluir_avaliacao_com_token_funciona(com_csrf, avaliacao):
    pagina = com_csrf.get(f"/restaurantes/{avaliacao.restaurante_id}").text
    com_csrf.post(
        f"/avaliacoes/{avaliacao.id}/excluir", data={"csrf_token": _token(pagina)}
    )
    assert Avaliacao.query.count() == 0


def test_remover_pela_lista_de_favoritos_funciona(com_csrf, usuario, restaurante):
    db.session.add(Favorito(usuario_id=usuario.id, restaurante_id=restaurante.id))
    db.session.commit()
    pagina = com_csrf.get("/favoritos").text
    com_csrf.post(
        f"/favoritos/{restaurante.id}/remover", data={"csrf_token": _token(pagina)}
    )
    assert Favorito.query.count() == 0


@pytest.mark.parametrize(
    ("origem", "destino"),
    [
        ("http://localhost/favoritos", "/favoritos"),
        ("http://malicioso.example/x", "/"),
        (None, "/"),
    ],
)
def test_token_invalido_avisa_e_nao_leva_para_outro_site(
    com_csrf, restaurante, origem, destino
):
    resposta = com_csrf.post(
        f"/favoritos/{restaurante.id}/adicionar",
        headers={"Referer": origem} if origem else {},
    )
    assert resposta.status_code == 302
    assert resposta.headers["Location"] == destino
    assert "Tente de novo" in com_csrf.get("/", follow_redirects=True).text


# --- nome malicioso no botão Excluir ----------------------------------------


@pytest.mark.parametrize("tela", ["/restaurantes/{r}", "/perfil", "/avaliacoes/{a}/editar"])
def test_nome_do_restaurante_nao_entra_no_onclick(cliente_logado, avaliacao, tela):
    avaliacao.restaurante.nome = NOME_MALICIOSO
    db.session.commit()
    pagina = cliente_logado.get(
        tela.format(r=avaliacao.restaurante_id, a=avaliacao.id)
    ).text
    cliques = [html.unescape(c) for c in re.findall(r'onclick="([^"]*)"', pagina)]
    assert any("confirmarExclusao" in c for c in cliques)
    assert not any("alert" in c for c in cliques)
