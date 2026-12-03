"""Explicitly migrate the configured database. Never logs its connection string."""

from api.db import DatabaseBackend, StorageUnavailableError, load_local_env


def main() -> None:
    load_local_env()
    backend = DatabaseBackend()
    try:
        backend.migrate()
    except StorageUnavailableError:
        raise SystemExit("Migration failed. Check database access and permissions.") from None
    print(f"FlowCast {backend.backend_name} schema migration completed.")


if __name__ == "__main__":
    main()
