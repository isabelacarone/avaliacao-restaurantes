"""Restaurante excluído (soft delete) não pode receber avaliação nova."""

from datetime import datetime, timezone

from app import db
from app.models import Avaliacao

DADOS = {
    "nota_atendimento": "4",
    "nota_ambiente": "4",
    "nota_prato": "5",
    "nota_preco": "3",
    "comentario": "Teste",
}


def _excluir(restaurante):
    restaurante.deletado_em = datetime.now(timezone.utc)
    db.session.commit()


def test_formulario_de_restaurante_excluido_da_404(cliente_logado, restaurante):
    _excluir(restaurante)
    assert cliente_logado.get(f"/avaliacoes/nova/{restaurante.id}").status_code == 404


def test_post_em_restaurante_excluido_nao_cria_avaliacao(cliente_logado, restaurante):
    _excluir(restaurante)
    resp = cliente_logado.post(f"/avaliacoes/nova/{restaurante.id}", data=DADOS)
    assert resp.status_code == 404
    assert Avaliacao.query.filter_by(restaurante_id=restaurante.id).count() == 0


def test_restaurante_ativo_continua_avaliavel(cliente_logado, restaurante):
    resp = cliente_logado.post(f"/avaliacoes/nova/{restaurante.id}", data=DADOS)
    assert resp.status_code in (200, 302)
    assert Avaliacao.query.filter_by(restaurante_id=restaurante.id).count() == 1
