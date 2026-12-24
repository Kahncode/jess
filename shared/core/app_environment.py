from enum import StrEnum


class AppEnvironment(StrEnum):
    LOCAL = "local"
    DEVELOPMENT = "dev"
    STAGING = "staging"
    PRODUCTION = "prod"
    # The end-to-end tests' stack (tests/e2e/compose.yaml): as in production, against a fake Google
    TEST = "test"
