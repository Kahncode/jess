"""The checks. Importing this package registers them all: a new check module is imported here."""

from jess_host.doctor.checks import (
    access,
    brain,
    calendar_writes,
    credentials,
    environment,
    folders,
    google,
    listeners,
    vault,
)

__all__ = [
    "access",
    "brain",
    "calendar_writes",
    "credentials",
    "environment",
    "folders",
    "google",
    "listeners",
    "vault",
]
