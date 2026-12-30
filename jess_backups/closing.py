"""
Jess's right to close the file of changes PostgreSQL is writing, so the copy to your bucket has the last ones (tech §2.8).

Only a superuser can give it, and `backups` is the only one of Jess's containers that is one. It is given at each start:
a database from before this right, such as one of an older release, gets it too.
"""

import psycopg

from shared.core.logging import get_logger

DATABASE = "dbname=jess"


def let_jess_close(conninfo: str = DATABASE) -> bool:
    """Whether Jess has the right now. The rest of the address is in the environment (deploy/compose.yaml)."""
    try:
        with psycopg.connect(conninfo) as connection:
            connection.execute("GRANT EXECUTE ON FUNCTION pg_switch_wal() TO jess_app")
    except psycopg.Error as error:
        get_logger().error("Jess could not be let to save its last changes", problem=str(error))
        return False
    return True
