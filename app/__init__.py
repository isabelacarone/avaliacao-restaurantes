"""Pacote principal da aplicação Mesa Certa."""

import logging
import os
import secrets
from logging.handlers import RotatingFileHandler
from urllib.parse import urlsplit

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_talisman import Talisman
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import OperationalError, ProgrammingError
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import get_config

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
csrf = CSRFProtect()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["200 per day"],
    headers_enabled=True,  # expõe X-RateLimit-* nas respostas
)

_CSP = {
    "default-src": "'self'",
    "style-src": ["'self'", "cdn.jsdelivr.net", "'unsafe-inline'"],
    "script-src": ["'self'", "cdn.jsdelivr.net", "'unsafe-inline'"],
    "img-src": ["'self'", "data:"],
    "font-src": ["'self'", "cdn.jsdelivr.net"],
}


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(get_config())

    # Confia em 1 nível de proxy (Render, nginx, etc.) para ler o IP real do cliente
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    limiter.init_app(app)
    csrf.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Faça login para acessar esta página."
    login_manager.login_message_category = "warning"

    if not app.debug and not app.testing:
        Talisman(app, force_https=False, content_security_policy=_CSP)
        _configurar_logging(app)

    from app.auth import auth_bp
    from app.avaliacoes import avaliacoes_bp
    from app.favoritos import favoritos_bp
    from app.restaurantes import restaurantes_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(restaurantes_bp)
    app.register_blueprint(avaliacoes_bp)
    app.register_blueprint(favoritos_bp)

    from app.models import user_loader_callback

    login_manager.user_loader(user_loader_callback)

    with app.app_context():
        _seed_inicial(app)
        if em_producao():
            _trancar_contas_de_exemplo()

    @app.route("/health")
    def health():
        try:
            db.session.execute(db.text("SELECT 1"))
            return {"status": "ok", "db": "connected"}, 200
        except Exception:
            return {"status": "error", "db": "unavailable"}, 500

    @app.errorhandler(RequestEntityTooLarge)
    def arquivo_muito_grande(erro: RequestEntityTooLarge) -> tuple:
        app.logger.warning("Upload rejeitado (>2 MB): %s", request.path)
        flash("A foto deve ter no máximo 2 MB.", "danger")
        destino = request.referrer or url_for("restaurantes.listar")
        return redirect(destino), 302

    @app.errorhandler(CSRFError)
    def token_invalido(erro: CSRFError):
        flash("Não foi possível confirmar o pedido. Tente de novo.", "warning")
        # Só volta para página deste site: o Referer pode vir de fora.
        origem = urlsplit(request.referrer or "")
        destino = origem.path if origem.netloc == request.host else ""
        if not destino.startswith("/") or destino.startswith("//"):
            destino = url_for("restaurantes.listar")
        return redirect(destino)

    @app.errorhandler(404)
    def pagina_nao_encontrada(erro):
        return render_template("erros/404.html"), 404

    @app.errorhandler(403)
    def acesso_negado(erro):
        return render_template("erros/403.html"), 403

    @app.errorhandler(500)
    def erro_interno(erro):
        import traceback
        app.logger.error("Erro interno: %s\n%s", erro, traceback.format_exc())
        return render_template("erros/500.html"), 500

    return app


def em_producao() -> bool:
    """Diz se o app está publicado. O Render define RENDER sozinho."""
    return os.environ.get("FLASK_ENV") == "production" or bool(
        os.environ.get("RENDER")
    )


def _trancar_contas_de_exemplo() -> None:
    """Troca por uma senha aleatória a senha pública das contas do seed.py."""
    from app.models import Usuario

    try:
        contas = Usuario.query.filter(Usuario.email.endswith("@example.com")).all()
        for conta in contas:
            if conta.check_senha("senha123"):
                conta.set_senha(secrets.token_urlsafe(32))
        db.session.commit()
    except (OperationalError, ProgrammingError):
        # Banco ainda sem tabelas: o flask db upgrade também passa por aqui.
        db.session.rollback()


def _seed_inicial(app: Flask) -> None:
    """Popula o banco com dados iniciais se estiver vazio."""
    import importlib.util
    import pathlib

    from app.models import Restaurante

    try:
        if Restaurante.query.first() is not None:
            return
        spec = importlib.util.spec_from_file_location(
            "seed", pathlib.Path(__file__).parent.parent / "seed.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.seed(app)
    except Exception as exc:
        logging.getLogger(__name__).warning("Seed ignorado: %s", exc)


def _configurar_logging(app: Flask) -> None:
    os.makedirs("logs", exist_ok=True)
    handler = RotatingFileHandler(
        "logs/mesa_certa.log", maxBytes=1_000_000, backupCount=3
    )
    handler.setLevel(logging.WARNING)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]"
        )
    )
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)
