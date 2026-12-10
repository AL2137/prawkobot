"""Repozytoria na Azure Cosmos DB for NoSQL (baza prawkobot, rozdz. 5.4 dokumentu 01).

Kontenery: questions (/category), users (/userId), attempts (/userId), reports (/questionId). Stan rozmowy (botstate)
obsługuje osobno CosmosDbPartitionedStorage z Bot Framework (patrz create_storage w app.py).
"""

from __future__ import annotations

import asyncio
import logging
from typing import List, Optional

from azure.cosmos import PartitionKey
from azure.cosmos.aio import CosmosClient, DatabaseProxy
from azure.cosmos.exceptions import CosmosResourceNotFoundError

from repositories.base import ProgressRepository, QuestionRepository, ReportRepository

logger = logging.getLogger(__name__)

QUESTIONS = "questions"
USERS = "users"
ATTEMPTS = "attempts"
REPORTS = "reports"


class CosmosContext:
    """Wspólny klient Cosmos DB. Bez klucza używa Managed Identity / az login (NFR-05);
    tożsamość potrzebuje wtedy roli „Cosmos DB Built-in Data Contributor”."""

    def __init__(
        self,
        endpoint: str,
        key: str = "",
        database: str = "prawkobot",
        create_if_missing: bool = True,
        attempts_ttl_seconds: Optional[int] = None,
    ):
        self._endpoint = endpoint
        self._key = key
        self._database_name = database
        self._create_if_missing = create_if_missing
        self._attempts_ttl = attempts_ttl_seconds
        self._client: Optional[CosmosClient] = None
        self._credential = None
        self._database: Optional[DatabaseProxy] = None
        self._lock = asyncio.Lock()

    async def database(self) -> DatabaseProxy:
        if self._database is not None:
            return self._database
        async with self._lock:
            if self._database is None:
                if self._key:
                    self._client = CosmosClient(self._endpoint, credential=self._key)
                else:
                    from azure.identity.aio import DefaultAzureCredential

                    self._credential = DefaultAzureCredential()
                    self._client = CosmosClient(self._endpoint, credential=self._credential)
                if self._create_if_missing:
                    database = await self._client.create_database_if_not_exists(self._database_name)
                    await database.create_container_if_not_exists(
                        id=QUESTIONS, partition_key=PartitionKey(path="/category")
                    )
                    await database.create_container_if_not_exists(id=USERS, partition_key=PartitionKey(path="/userId"))
                    await database.create_container_if_not_exists(
                        id=ATTEMPTS,
                        partition_key=PartitionKey(path="/userId"),
                        default_ttl=self._attempts_ttl,
                    )
                    await database.create_container_if_not_exists(
                        id=REPORTS, partition_key=PartitionKey(path="/questionId")
                    )
                else:
                    database = self._client.get_database_client(self._database_name)
                self._database = database
        return self._database

    async def check(self, timeout_seconds: float = 5.0) -> bool:
        """Health-check: czy baza odpowiada (odczyt metadanych bazy, ok. 1 RU)."""
        try:
            database = await asyncio.wait_for(self.database(), timeout_seconds)
            await asyncio.wait_for(database.read(), timeout_seconds)
            return True
        except Exception as error:  # noqa: BLE001 - każdy błąd oznacza niedostępną bazę
            logger.error("Cosmos DB nie odpowiada na health-check: %s", type(error).__name__)
            return False

    async def container(self, name: str):
        return (await self.database()).get_container_client(name)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
        if self._credential is not None:
            await self._credential.close()


class CosmosQuestionRepository(QuestionRepository):
    def __init__(self, context: CosmosContext):
        self._context = context

    async def list_questions(self) -> List[dict]:
        container = await self._context.container(QUESTIONS)
        return [_strip_system_fields(item) async for item in container.read_all_items()]

    async def upsert_questions(self, questions: List[dict]) -> int:
        container = await self._context.container(QUESTIONS)
        for question in questions:
            await container.upsert_item(question)
        return len(questions)


class CosmosProgressRepository(ProgressRepository):
    def __init__(self, context: CosmosContext):
        self._context = context

    async def add_attempts(self, attempts: List[dict]) -> None:
        container = await self._context.container(ATTEMPTS)
        await asyncio.gather(*(container.create_item(attempt) for attempt in attempts))

    async def list_attempts(self, user_id: str, kind: Optional[str] = None) -> List[dict]:
        container = await self._context.container(ATTEMPTS)
        query = "SELECT * FROM c WHERE c.userId = @userId"
        parameters = [{"name": "@userId", "value": user_id}]
        if kind:
            query += " AND c.kind = @kind"
            parameters.append({"name": "@kind", "value": kind})
        query += " ORDER BY c.ts ASC"
        items = container.query_items(query=query, parameters=parameters, partition_key=user_id)
        return [_strip_system_fields(item) async for item in items]

    async def get_user(self, user_id: str) -> Optional[dict]:
        container = await self._context.container(USERS)
        try:
            return _strip_system_fields(await container.read_item(user_id, partition_key=user_id))
        except CosmosResourceNotFoundError:
            return None

    async def upsert_user(self, user: dict) -> None:
        container = await self._context.container(USERS)
        await container.upsert_item({**user, "id": user["userId"]})

    async def delete_user_data(self, user_id: str) -> int:
        removed = 0
        attempts = await self._context.container(ATTEMPTS)
        ids = [
            item["id"]
            async for item in attempts.query_items(
                query="SELECT c.id FROM c WHERE c.userId = @userId",
                parameters=[{"name": "@userId", "value": user_id}],
                partition_key=user_id,
            )
        ]
        for item_id in ids:
            await attempts.delete_item(item_id, partition_key=user_id)
            removed += 1
        users = await self._context.container(USERS)
        try:
            await users.delete_item(user_id, partition_key=user_id)
            removed += 1
        except CosmosResourceNotFoundError:
            pass
        return removed


class CosmosReportRepository(ReportRepository):
    def __init__(self, context: CosmosContext):
        self._context = context

    async def add_report(self, report: dict) -> None:
        container = await self._context.container(REPORTS)
        await container.create_item(report)

    async def list_reports(self) -> List[dict]:
        container = await self._context.container(REPORTS)
        items = container.query_items(query="SELECT * FROM c ORDER BY c.ts ASC")
        return [_strip_system_fields(item) async for item in items]


def _strip_system_fields(item: dict) -> dict:
    return {k: v for k, v in item.items() if not k.startswith("_")}
