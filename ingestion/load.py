import argparse
from dataclasses import dataclass
from pathlib import Path

import snowflake.connector
from snowflake.connector import DictCursor

DEFAULT_SOURCE_DIR = Path(__file__).resolve().parent.parent / "data" / "output"
WAREHOUSE = "PIPELINE_WH"
RAW_SCHEMA = "HOSPITAL.RAW"
STAGE = f"{RAW_SCHEMA}.LANDING"


@dataclass(frozen=True, slots=True)
class RawSource:
    table: str
    files: str

    @property
    def qualified_table(self) -> str:
        return f"{RAW_SCHEMA}.{self.table}"

    @property
    def stage_folder(self) -> str:
        return f"@{STAGE}/{self.table.lower()}/"


@dataclass(frozen=True, slots=True)
class LoadResult:
    source: RawSource
    uploaded_files: int
    loaded_files: int
    loaded_rows: int

    def __str__(self) -> str:
        return (
            f"{self.source.table}: {self.uploaded_files} file(s) uploaded, "
            f"{self.loaded_files} file(s) with {self.loaded_rows} row(s) loaded"
        )


SOURCES = (
    RawSource("PATIENTS", "patients.csv"),
    RawSource("CLINICS", "clinics.csv"),
    RawSource("PROVIDERS", "providers.csv"),
    RawSource("APPOINTMENTS", "appointments/*.csv"),
)


def main() -> None:
    args = parse_args()
    source_dir = args.source.resolve()
    if missing := [source.files for source in SOURCES if not any(source_dir.glob(source.files))]:
        raise SystemExit(
            f"No files match {', '.join(missing)} in {source_dir}. Run data/generate.py first."
        )
    with (
        snowflake.connector.connect(
            connection_name=args.connection,
            enable_server_session_keep_alive_auto_detection=False,
        ) as connection,
        connection.cursor(DictCursor) as cursor,
    ):
        cursor.execute(f"USE WAREHOUSE {WAREHOUSE}")
        if args.reset:
            for source in SOURCES:
                reset(cursor, source)
        for source in SOURCES:
            print(load(cursor, source, source_dir))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upload the CSV files from data/ to a Snowflake stage and copy them into "
        "the RAW tables. Files that were loaded before are skipped."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE_DIR,
        help="folder with the CSV files written by data/",
    )
    parser.add_argument(
        "--connection",
        default="default",
        help="connection name in ~/.snowflake/connections.toml",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="empty the stage and the RAW tables first; use it after data/generate.py starts over",
    )
    return parser.parse_args()


def reset(cursor: DictCursor, source: RawSource) -> None:
    cursor.execute(f"REMOVE {source.stage_folder}")
    cursor.execute(f"TRUNCATE TABLE {source.qualified_table}")


def load(cursor: DictCursor, source: RawSource, source_dir: Path) -> LoadResult:
    uploads = cursor.execute(
        f"PUT 'file://{source_dir / source.files}' {source.stage_folder} "
        "AUTO_COMPRESS = TRUE OVERWRITE = FALSE"
    ).fetchall()
    copies = cursor.execute(
        f"COPY INTO {source.qualified_table} FROM {source.stage_folder} "
        "MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE "
        "INCLUDE_METADATA = (_SOURCE_FILE = METADATA$FILENAME, _LOADED_AT = METADATA$START_SCAN_TIME)"
    ).fetchall()
    loaded = [copy for copy in copies if copy["status"] == "LOADED"]
    return LoadResult(
        source=source,
        uploaded_files=sum(upload["status"] == "UPLOADED" for upload in uploads),
        loaded_files=len(loaded),
        loaded_rows=sum(copy["rows_loaded"] for copy in loaded),
    )


if __name__ == "__main__":
    main()
