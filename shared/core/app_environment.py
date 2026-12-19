from enum import StrEnum


class AppEnvironment(StrEnum):
    LOCAL = "local"
    DEVELOPMENT = "dev"
    STAGING = "staging"
    PRODUCTION = "prod"
