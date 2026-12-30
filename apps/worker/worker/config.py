from knowledgeos_common.storage import StorageSettings
from pydantic import SecretStr


class WorkerSettings(StorageSettings):
    worker_database_url: SecretStr
