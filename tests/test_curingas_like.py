"""'%' e '_' digitados pelo usuário são texto, não curingas do LIKE."""

import pytest
from wtforms.validators import ValidationError

from app import db
from app.models import Restaurante
from app.validators import UniqueNomeRestaurante


def _criar(nome):
    r = Restaurante(nome=nome, categoria="brasileira", faixa_preco="moderado", endereco="Rua A, 1")
    db.session.add(r)
    db.session.commit()
    return r


class _Campo:
    def __init__(self, data):
        self.data = data


@pytest.mark.parametrize("nome", ["Bar_", "B_rs", "%", "Ba%", "Bars\\"])
def test_nome_com_curinga_nao_bloqueia_outro_restaurante(app_ctx, nome):
    _criar("Bars")
    UniqueNomeRestaurante()(None, _Campo(nome))  # não deve levantar ValidationError


def test_nome_igual_ainda_bloqueia_ignorando_maiusculas(app_ctx):
    _criar("Bar_ do Zé")
    with pytest.raises(ValidationError):
        UniqueNomeRestaurante()(None, _Campo("  bar_ DO zé "))


@pytest.mark.parametrize("termo", ["_", "%", "B_r"])
def test_busca_trata_curinga_como_texto(client, app_ctx, termo):
    _criar("Bars")
    resp = client.get("/", query_string={"q": termo})
    assert resp.status_code == 200
    assert b"Bars" not in resp.data


def test_busca_encontra_nome_com_porcentagem(client, app_ctx):
    _criar("Cozinha 100% Vegana")
    _criar("Bars")
    resp = client.get("/", query_string={"q": "100%"})
    assert b"Cozinha 100% Vegana" in resp.data
    assert b"Bars" not in resp.data
