"""The checks. Importing this package registers them all: a new check module is imported here."""

from jess_host.doctor.checks import (
    access,
    brain,
    calendar_writes,
    credentials,
    drive_reach,
    egress,
    environment,
    folders,
    google,
    listeners,
    mail_sending,
    mail_writes,
    parsing,
    push,
    sandbox,
    vault,
)

__all__ = [
    "access",
    "brain",
    "calendar_writes",
    "credentials",
    "drive_reach",
    "egress",
    "environment",
    "folders",
    "google",
    "listeners",
    "mail_sending",
    "mail_writes",
    "parsing",
    "push",
    "sandbox",
    "vault",
]
