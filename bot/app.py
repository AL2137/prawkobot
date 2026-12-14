"""Punkt wejścia aplikacji PrawkoBot (aiohttp).

Endpointy:
- POST /api/messages : aktywności z Azure AI Bot Service lub Bot Framework Emulator
- GET  /health       : health-check dla App Service; 503, gdy Cosmos DB nie odpowiada
- POST /api/token    : wymiana sekretu Direct Line na krótkotrwały token dla Web Chat
- GET  /             : strona demo z Web Chat, jeśli istnieje plik static/index.html
- GET  /prywatnosc   : polityka prywatności (adres do Teams i Messengera)
- GET  /regulamin    : regulamin

Uruchomienie lokalne: python app.py, a następnie w Emulatorze adres http://localhost:3978/api/messages.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import jwt
from aiohttp import ClientError, ClientSession, ClientTimeout, web
from aiohttp.web import Request, Response, json_response
from botbuilder.core import ConversationState, MemoryStorage, Storage, TurnContext
from botbuilder.core.integration import aiohttp_error_middleware
from botbuilder.integration.aiohttp import CloudAdapter, ConfigurationBotFrameworkAuthentication
from botbuilder.schema import Activity, ActivityTypes

from bot.prawko_bot import PrawkoBot
from config import BASE_DIR, DefaultConfig
from dialogs.common import BotServices
from dialogs.main_dialog import MainDialog
from repositories.memory_repo import InMemoryProgressRepository, InMemoryReportRepository, JsonQuestionRepository
from resources import texts_pl as T
from services import telemetry
from services.ai_service import AiService
from services.intent_service import IntentService
from services.progress_service import ProgressService
from services.question_service import QuestionService
from services.rate_limit import RateLimiter
from services.report_service import ReportService

logger = logging.getLogger("prawkobot")

# Typowany klucz aplikacji aiohttp (zamiast app["services"], które daje NotAppKeyWarning).
SERVICES_KEY = web.AppKey("services", BotServices)
HOUR_SECONDS = 3600


def client_ip(forwarded_for: Optional[str], remote: Optional[str]) -> str:
    """Adres klienta do limitu żądań. Za serwerem pośredniczącym App Service prawdziwy adres jest
    ostatnim wpisem X-Forwarded-For (wcześniejsze wpisy może dopisać sam klient), często z portem."""
    last = (forwarded_for or "").split(",")[-1].strip()
    if not last:
        return remote or "unknown"
    if last.startswith("["):  # [IPv6]:port
        return last[1 : last.find("]")]
    if last.count(":") == 1:  # IPv4:port
        return last.split(":")[0]
    return last


def _file_handler(path: Path):
    async def handler(_: Request) -> web.FileResponse:
        return web.FileResponse(path, headers={"Content-Type": "text/html; charset=utf-8"})

    return handler


def create_storage(config: DefaultConfig) -> Storage:
    """Stan rozmowy: CosmosDbPartitionedStorage w Azure, pamięć RAM lokalnie."""
    if config.use_cosmos and config.COSMOS_KEY:
        from botbuilder.azure import CosmosDbPartitionedConfig, CosmosDbPartitionedStorage

        return CosmosDbPartitionedStorage(
            CosmosDbPartitionedConfig(
                cosmos_db_endpoint=config.COSMOS_ENDPOINT,
                auth_key=config.COSMOS_KEY,
                database_id=config.COSMOS_DATABASE,
                container_id=config.COSMOS_BOTSTATE_CONTAINER,
                compatibility_mode=False,
            )
        )
    if config.use_cosmos:
        logger.warning(
            "COSMOS_KEY nie ustawiony: CosmosDbPartitionedStorage wymaga klucza, stan rozmowy trzymam w pamięci"
        )
    return MemoryStorage()


def create_services(config: DefaultConfig) -> tuple[BotServices, object]:
    """Buduje serwisy. Zwraca też kontekst Cosmos DB (lub None), żeby zamknąć go przy wyłączeniu."""
    cosmos_context = None
    if config.use_cosmos:
        from repositories.cosmos_repo import (
            CosmosContext,
            CosmosProgressRepository,
            CosmosQuestionRepository,
            CosmosReportRepository,
        )

        cosmos_context = CosmosContext(
            endpoint=config.COSMOS_ENDPOINT,
            key=config.COSMOS_KEY,
            database=config.COSMOS_DATABASE,
            # Tworzenie bazy i kontenerów to operacja płaszczyzny zarządzania: przy Managed
            # Identity bazę i kontenery trzeba utworzyć wcześniej, a aplikacja tylko z nich korzysta.
            create_if_missing=bool(config.COSMOS_KEY),
        )
        question_repo = CosmosQuestionRepository(cosmos_context)
        progress_repo = CosmosProgressRepository(cosmos_context)
        report_repo = CosmosReportRepository(cosmos_context)
    else:
        question_repo = JsonQuestionRepository(config.QUESTIONS_FILE)
        progress_repo = InMemoryProgressRepository()
        report_repo = InMemoryReportRepository()

    ai = AiService(
        endpoint=config.AZURE_OPENAI_ENDPOINT,
        api_key=config.AZURE_OPENAI_API_KEY,
        deployment=config.AZURE_OPENAI_DEPLOYMENT,
        api_version=config.AZURE_OPENAI_API_VERSION,
        timeout_seconds=config.AI_TIMEOUT_SECONDS,
        temperature=config.AI_TEMPERATURE,
        max_input_chars=config.AI_MAX_INPUT_CHARS,
        call_limiter=RateLimiter(config.AI_CALLS_PER_HOUR, HOUR_SECONDS),
    )
    services = BotServices(
        questions=QuestionService(question_repo, config.EXAM),
        progress=ProgressService(progress_repo, daily_goal=config.EXAM.daily_goal),
        ai=ai,
        intents=IntentService(ai),
        exam=config.EXAM,
        user_id_salt=config.USER_ID_SALT,
        expert_limiter=RateLimiter(config.EXPERT_LIMIT_PER_HOUR, HOUR_SECONDS),
        reports=ReportService(report_repo, RateLimiter(config.REPORT_LIMIT_PER_HOUR, HOUR_SECONDS)),
    )
    return services, cosmos_context


def create_app(config: DefaultConfig | None = None) -> web.Application:
    config = config or DefaultConfig()
    telemetry.configure(config.APPLICATIONINSIGHTS_CONNECTION_STRING)

    adapter = CloudAdapter(ConfigurationBotFrameworkAuthentication(config))
    conversation_state = ConversationState(create_storage(config))
    services, cosmos_context = create_services(config)
    bot = PrawkoBot(conversation_state, MainDialog(services))

    async def on_error(context: TurnContext, error: Exception):
        logger.error("Nieobsłużony błąd w turze: %s", error)
        traceback.print_exc(file=sys.stderr)
        await context.send_activity(T.ERROR_GENERIC)
        if context.activity.channel_id == "emulator":
            await context.send_activity(
                Activity(
                    label="TurnError",
                    name="on_turn_error Trace",
                    timestamp=datetime.now(timezone.utc),
                    type=ActivityTypes.trace,
                    value=f"{error}",
                    value_type="https://www.botframework.com/schemas/error",
                )
            )
        # Czyścimy stan rozmowy, żeby uszkodzony stan dialogu nie zapętlał błędu.
        await conversation_state.delete(context)

    adapter.on_turn_error = on_error

    async def messages(req: Request) -> Response:
        try:
            return await adapter.process(req, bot)
        except jwt.PyJWTError as error:
            # Uszkodzony token JWT to błąd uwierzytelnienia (401), a nie błąd serwera.
            logger.warning("Odrzucono żądanie z nieprawidłowym tokenem: %s", error)
            raise web.HTTPUnauthorized() from error

    async def health(_: Request) -> Response:
        # Bez działającej bazy bot nie zapisze postępów ani nie pobierze pytań: 503 sprawia,
        # że App Service (Health check) wyłącza i restartuje taką instancję.
        healthy = cosmos_context is None or await cosmos_context.check(config.HEALTH_TIMEOUT_SECONDS)
        return json_response(
            {
                "status": "ok" if healthy else "error",
                "storage": "memory" if cosmos_context is None else "cosmos",
                "ai": "azure-openai" if services.ai.available else "static",
                "telemetry": telemetry.is_enabled(),
            },
            status=200 if healthy else 503,
        )

    token_limiter = RateLimiter(config.TOKEN_LIMIT_PER_HOUR, HOUR_SECONDS)

    async def token(req: Request) -> Response:
        if not config.DIRECT_LINE_SECRET:
            return json_response({"error": "Direct Line nie jest skonfigurowany"}, status=503)
        ip = client_ip(req.headers.get("X-Forwarded-For"), req.remote)
        if not token_limiter.hit(ip):
            # Publiczny endpoint bez logowania: limit chroni przed masowym pobieraniem tokenów.
            logger.warning("Przekroczony limit /api/token dla jednego adresu IP")
            return json_response(
                {"error": "Za dużo żądań, spróbuj później"},
                status=429,
                headers={"Retry-After": str(token_limiter.retry_after(ip))},
            )
        user_id = f"dl_{uuid.uuid4().hex}"
        try:
            async with ClientSession(timeout=ClientTimeout(total=10)) as session:
                async with session.post(
                    f"{config.DIRECT_LINE_ENDPOINT.rstrip('/')}/v3/directline/tokens/generate",
                    headers={"Authorization": f"Bearer {config.DIRECT_LINE_SECRET}"},
                    json={"user": {"id": user_id}},
                ) as response:
                    if response.status != 200:
                        logger.error("Direct Line zwrócił %s przy generowaniu tokenu", response.status)
                        return json_response({"error": "Nie udało się pobrać tokenu"}, status=502)
                    data = await response.json()
        except (ClientError, asyncio.TimeoutError) as error:
            # Awaria sieci lub usługi Direct Line to błąd zależności (502), a nie błąd aplikacji (500).
            logger.error("Brak połączenia z Direct Line przy generowaniu tokenu: %s", type(error).__name__)
            return json_response({"error": "Nie udało się pobrać tokenu"}, status=502)
        # Web Chat musi używać tej samej domeny Direct Line, z której pochodzi token (np. regionu UE).
        domain = f"{config.DIRECT_LINE_ENDPOINT.rstrip('/')}/v3/directline"
        return json_response(
            {"token": data["token"], "userId": user_id, "expiresIn": data.get("expires_in"), "domain": domain}
        )

    app = web.Application(middlewares=[aiohttp_error_middleware])
    app.router.add_post("/api/messages", messages)
    app.router.add_get("/health", health)
    app.router.add_post("/api/token", token)

    static_dir = Path(BASE_DIR) / "static"
    if (static_dir / "index.html").exists():

        async def index(_: Request) -> web.FileResponse:
            return web.FileResponse(static_dir / "index.html")

        app.router.add_get("/", index)
        app.router.add_static("/static", static_dir)

    # Polityka prywatności i regulamin: ich adresy podaje się przy publikacji bota w Teams i Messengerze.
    for route, page in (("/prywatnosc", "prywatnosc.html"), ("/regulamin", "regulamin.html")):
        if (static_dir / page).exists():
            app.router.add_get(route, _file_handler(static_dir / page))

    async def on_cleanup(_: web.Application):
        if cosmos_context is not None:
            await cosmos_context.close()

    app.on_cleanup.append(on_cleanup)
    app[SERVICES_KEY] = services
    return app


def init_func(argv=None) -> web.Application:
    """Fabryka dla polecenia startowego App Service:
    python -m aiohttp.web -H 0.0.0.0 -P 8000 app:init_func"""
    logging.basicConfig(level=logging.INFO)
    return create_app()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    cfg = DefaultConfig()
    web.run_app(create_app(cfg), host="localhost", port=cfg.PORT)
