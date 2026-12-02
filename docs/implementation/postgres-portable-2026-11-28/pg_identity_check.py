"""Refuse unless MEDTWIN_CHECK_URL reaches this run's portable server and database: the database comment must carry
the run id and the server's data directory must be the expected one. Prints OK or the reason; exit 0 only on OK."""
import os
import sys

from sqlalchemy import create_engine, text

run_id, expected_dir = sys.argv[1], os.path.normcase(os.path.normpath(sys.argv[2]))
engine = create_engine(os.environ["MEDTWIN_CHECK_URL"])
try:
    with engine.connect() as connection:
        comment, directory, database = connection.execute(text(
            "SELECT shobj_description(oid, 'pg_database'), current_setting('data_directory'), current_database() "
            "FROM pg_database WHERE datname = current_database()")).one()
finally:
    engine.dispose()
if comment != f"medtwin-synthetic-acceptance {run_id}":
    sys.exit("REFUSED: database marker does not match this run")
if os.path.normcase(os.path.normpath(directory)) != expected_dir:
    sys.exit("REFUSED: server data directory is not the portable test cluster")
if database != "medtwin_acceptance":
    sys.exit("REFUSED: not the acceptance database")
print("OK")
