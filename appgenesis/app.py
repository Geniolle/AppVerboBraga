
from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from appgenesis.config.settings import is_production, settings

logger = logging.getLogger(__name__)
from appgenesis.domains.adam import similarity as adam_similarity
from appgenesis.routes.adam import router as adam_router
from appgenesis.routes.auth import router as auth_router
from appgenesis.routes.bookstore import router as bookstore_router
from appgenesis.routes.canteen import router as canteen_router
from appgenesis.routes.empresa import router as empresa_router
from appgenesis.routes.support import router as support_router
from appgenesis.routes.entities import router as entity_router
from appgenesis.routes.landing import router as landing_router
from appgenesis.routes.messages import router as messages_router
from appgenesis.routes.mobile_adam import router as mobile_adam_router
from appgenesis.routes.mobile_bookstore_catalog import router as mobile_bookstore_catalog_router
from appgenesis.routes.mobile_bookstore_caixa import router as mobile_bookstore_caixa_router
from appgenesis.routes.mobile_canteen_invoices import router as mobile_canteen_invoices_router
from appgenesis.routes.mobile_bookstore_pos import router as mobile_bookstore_pos_router
from appgenesis.routes.mobile_supplies_scanner import router as mobile_supplies_scanner_router
from appgenesis.routes.mobile_routes import router as mobile_router
from appgenesis.routes.profile import router as profile_router
from appgenesis.routes.supplies import router as supplies_router
from appgenesis.routes.users import router as user_router
from appgenesis.routes.webhooks import router as webhook_router


def create_app() -> FastAPI:
    production = is_production()
    app = FastAPI(
        title="AppGenesis User Admin",
        openapi_url=None if production else "/openapi.json",
    )
    app.mount("/static", StaticFiles(directory=str(settings.STATIC_DIR)), name="static")

    from starlette.middleware.base import BaseHTTPMiddleware

    from appgenesis.services.access_write_guard import access_write_guard_middleware
    from appgenesis.services.csrf import csrf_middleware

    from appgenesis.services.process_settings.normalizers import (
        _MENU_REQUEST_ENTITY_ID_V1,
        set_menu_request_entity_id_v1,
    )
    from appgenesis.services.session import get_session_entity_id

    # ###################################################################################
    # (1) ENTIDADE ATIVA PARA LER/GRAVAR A LINHA CERTA DE sidebar_menu_settings
    # ###################################################################################
    async def menu_request_entity_middleware(request, call_next):
        token = set_menu_request_entity_id_v1(get_session_entity_id(request))
        try:
            return await call_next(request)
        finally:
            _MENU_REQUEST_ENTITY_ID_V1.reset(token)

    # Adicionado primeiro = mais interno: corre dentro do SessionMiddleware (precisa de request.session).
    app.add_middleware(BaseHTTPMiddleware, dispatch=menu_request_entity_middleware)
    app.add_middleware(BaseHTTPMiddleware, dispatch=access_write_guard_middleware)

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.APP_SECRET_KEY,
        same_site="lax",
        https_only=production,
    )
    app.add_middleware(BaseHTTPMiddleware, dispatch=csrf_middleware)

    @app.get("/health")
    async def health_check():
        try:
            from appgenesis.db.session import SessionLocal
            session = SessionLocal()
            try:
                session.execute(text("SELECT 1"))
                return JSONResponse(
                    {"status": "healthy", "version": "1.0"},
                    status_code=200
                )
            finally:
                session.close()
        except Exception as exc:
            logger.error("Health check failed: %s", exc, exc_info=True)
            raise HTTPException(
                status_code=503,
                detail="Service unavailable"
            )

    app.include_router(adam_router)
    adam_similarity.start()
    app.include_router(messages_router)
    app.include_router(mobile_router)
    app.include_router(mobile_adam_router)
    app.include_router(mobile_bookstore_pos_router)
    app.include_router(mobile_bookstore_catalog_router)
    app.include_router(mobile_bookstore_caixa_router)
    app.include_router(mobile_supplies_scanner_router)
    app.include_router(mobile_canteen_invoices_router)
    app.include_router(landing_router)
    app.include_router(auth_router)
    app.include_router(profile_router)
    app.include_router(webhook_router)
    app.include_router(entity_router)
    app.include_router(empresa_router)
    app.include_router(support_router)
    app.include_router(bookstore_router)
    app.include_router(canteen_router)
    app.include_router(supplies_router)
    app.include_router(user_router)
    return app
