"""O início com banco vazio carrega os dados uma vez, sem recriar o app."""

import app as pacote
from app import create_app, db
from app.models import Restaurante, Usuario


def test_banco_vazio_carrega_os_dados_sem_recriar_o_app(tmp_path, monkeypatch):
    config = {
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'vazio.db'}",
    }
    with create_app(test_config=config).app_context():
        db.create_all()

    recriacoes = []

    def proibido(*args, **kwargs):
        recriacoes.append(args)
        raise RuntimeError("o seed.py recriou o app")

    monkeypatch.setattr(pacote, "create_app", proibido)
    aplicacao = create_app(test_config=config)

    assert recriacoes == []
    with aplicacao.app_context():
        assert Restaurante.query.count() == 20
        assert Usuario.query.count() == 8
        db.engine.dispose()
