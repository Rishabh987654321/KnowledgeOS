from knowledgeos_common.scanner import ScannerSettings
from knowledgeos_common.storage import StorageSettings
from knowledgeos_rag.embeddings import EmbeddingSettings
from pydantic import Field, SecretStr


class WorkerSettings(StorageSettings, EmbeddingSettings, ScannerSettings):
    worker_database_url: SecretStr
    max_concurrent_jobs: int = Field(default=2, ge=1, le=16)
