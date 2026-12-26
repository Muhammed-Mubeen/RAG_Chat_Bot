import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from azure.core.credentials_async import AsyncTokenCredential
from azure.core.exceptions import AzureError, ResourceExistsError
from azure.storage.blob.aio import ContainerClient
from azure.storage.queue.aio import QueueClient

logger = logging.getLogger(__name__)

_AZURITE_ACCOUNT_NAME = "devstoreaccount1"
_AZURITE_ACCOUNT_KEY = (
    "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="
)


def _resolve_local_endpoints(blob_endpoint: str, queue_endpoint: str) -> tuple[str, str]:
    resolved_queue = queue_endpoint
    if blob_endpoint.startswith("http://") and ":10000/" in blob_endpoint:
        resolved_queue = blob_endpoint.replace(":10000/", ":10001/", 1).replace(".blob.", ".queue.", 1)
    return blob_endpoint, resolved_queue


def _azurite_connection_string(resolved_blob: str, resolved_queue: str) -> str:
    blob_prefix = resolved_blob.split("/devstoreaccount1", 1)[0]
    queue_prefix = resolved_queue.split("/devstoreaccount1", 1)[0]
    return (
        f"DefaultEndpointsProtocol=http;"
        f"AccountName={_AZURITE_ACCOUNT_NAME};"
        f"AccountKey={_AZURITE_ACCOUNT_KEY};"
        f"BlobEndpoint={blob_prefix}/{_AZURITE_ACCOUNT_NAME};"
        f"QueueEndpoint={queue_prefix}/{_AZURITE_ACCOUNT_NAME};"
    )


@asynccontextmanager
async def storage_clients(
    *,
    credential: AsyncTokenCredential,
    blob_endpoint: str,
    queue_endpoint: str,
    container_name: str,
    queue_name: str,
) -> AsyncGenerator[tuple[ContainerClient, QueueClient]]:
    """Yield ``(container_client, queue_client)`` for the duration of the block."""
    is_http = blob_endpoint.startswith("http://") or queue_endpoint.startswith("http://")
    resolved_blob, resolved_queue = _resolve_local_endpoints(blob_endpoint, queue_endpoint)

    if is_http:
        conn_str = _azurite_connection_string(resolved_blob, resolved_queue)
        async with (
            ContainerClient.from_connection_string(
                conn_str=conn_str,
                container_name=container_name,
            ) as container_client,
            QueueClient.from_connection_string(
                conn_str=conn_str,
                queue_name=queue_name,
            ) as queue_client,
        ):
            try:
                await container_client.create_container()
            except ResourceExistsError:
                logger.debug(
                    "Azurite blob container already exists",
                    extra={
                        "operation": "create_container",
                        "provider": "azurite",
                        "container_name": container_name,
                    },
                )
            except AzureError:
                logger.exception(
                    "Azurite blob container creation failed",
                    extra={
                        "operation": "create_container",
                        "provider": "azurite",
                        "container_name": container_name,
                    },
                )
                raise

            try:
                await queue_client.create_queue()
            except ResourceExistsError:
                logger.debug(
                    "Azurite queue already exists",
                    extra={
                        "operation": "create_queue",
                        "provider": "azurite",
                        "queue_name": queue_name,
                    },
                )
            except AzureError:
                logger.exception(
                    "Azurite queue creation failed",
                    extra={
                        "operation": "create_queue",
                        "provider": "azurite",
                        "queue_name": queue_name,
                    },
                )
                raise

            yield container_client, queue_client
        return

    async with (
        ContainerClient(
            account_url=resolved_blob,
            container_name=container_name,
            credential=credential,
        ) as container_client,
        QueueClient(
            account_url=resolved_queue,
            queue_name=queue_name,
            credential=credential,
        ) as queue_client,
    ):
        yield container_client, queue_client