"""The checks. Importing this package registers them all: a new check module is imported here."""

from jess_host.doctor.checks import (
    access,
    brain,
    calendar_writes,
    credentials,
    egress,
    environment,
    folders,
    google,
    home_route,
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
    "egress",
    "environment",
    "folders",
    "google",
    "home_route",
    "listeners",
    "mail_sending",
    "mail_writes",
    "parsing",
    "push",
    "sandbox",
    "vault",
]
