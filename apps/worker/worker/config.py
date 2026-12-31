from knowledgeos_common.scanner import ScannerSettings
from knowledgeos_common.storage import StorageSettings
from knowledgeos_rag.embeddings import EmbeddingSettings
from pydantic import Field, SecretStr


class WorkerSettings(StorageSettings, EmbeddingSettings, ScannerSettings):
    worker_database_url: SecretStr
    max_concurrent_jobs: int = Field(default=2, ge=1, le=16)
    # What reading one file may use. A small server needs less memory and more time.
    parser_memory_mb: int = Field(default=768, ge=64, le=4096)
    parser_timeout_seconds: int = Field(default=60, ge=5, le=900)
