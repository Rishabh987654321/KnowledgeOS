from knowledgeos_common.settings import CommonSettings
from pydantic import SecretStr


class WorkerSettings(CommonSettings):
    worker_database_url: SecretStr
