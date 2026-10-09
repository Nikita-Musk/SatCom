"""
Fill the reference catalogues from public sources (data/ and the database; nothing is committed to git).

Satellites: CelesTrak GEO group (orbital elements, JSON). The sub-satellite longitude is computed from the elements.
Places:     GeoNames cities15000 (CC BY 4.0) with Russian names from the GeoNames alternate-names file; only
            countries of Europe, Asia and Africa are kept.

Usage:
    python -m app.infrastructure.catalog_import satellites [file.json]
    python -m app.infrastructure.catalog_import places [dir]        # dir with cities15000.txt, countryInfo.txt, RU.txt
"""
import csv
import io
import json
import sys
import zipfile
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

from sqlalchemy.orm import Session

from app.calculations.orbit import drift_deg_per_day, geostationary_longitude_deg
from app.domain.catalog import CatalogSatellite, Country, Place

CELESTRAK_GEO_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP=geo&FORMAT=json"
GEONAMES_URL = "https://download.geonames.org/export/dump/"
CONTINENTS = ("EU", "AS", "AF")
# Геостационарной считаем орбиту с периодом, близким к звёздным суткам, и малым наклонением
MAX_INCLINATION_DEG = 16.0
MAX_ECCENTRICITY = 0.05
MAX_DRIFT_DEG_PER_DAY = 10.0


# --- satellites -----------------------------------------------------------------------------------------


def satellites_from_celestrak(records: Iterable[dict[str, object]], source: str = "CelesTrak GEO") -> list[CatalogSatellite]:
    """Geostationary satellites from CelesTrak GP records; other orbits and broken records are skipped."""
    result: dict[int, CatalogSatellite] = {}
    for record in records:
        try:
            inclination = float(record["INCLINATION"])  # type: ignore[arg-type]
            eccentricity = float(record["ECCENTRICITY"])  # type: ignore[arg-type]
            mean_motion = float(record["MEAN_MOTION"])  # type: ignore[arg-type]
            drift = drift_deg_per_day(mean_motion)
            if inclination > MAX_INCLINATION_DEG or eccentricity > MAX_ECCENTRICITY or abs(drift) > MAX_DRIFT_DEG_PER_DAY:
                continue
            epoch = datetime.fromisoformat(str(record["EPOCH"])).replace(tzinfo=None)
            longitude = geostationary_longitude_deg(
                epoch,
                float(record["RA_OF_ASC_NODE"]),  # type: ignore[arg-type]
                float(record["ARG_OF_PERICENTER"]),  # type: ignore[arg-type]
                float(record["MEAN_ANOMALY"]),  # type: ignore[arg-type]
                inclination,
                eccentricity,
            )
            norad = int(record["NORAD_CAT_ID"])  # type: ignore[call-overload]
        except (KeyError, ValueError, TypeError):
            continue
        result[norad] = CatalogSatellite(
            norad_id=norad,
            name=str(record.get("OBJECT_NAME", f"NORAD {norad}")).strip(),
            longitude_deg=round(longitude, 3),
            inclination_deg=round(inclination, 3),
            drift_deg_per_day=round(drift, 4),
            epoch=epoch.replace(tzinfo=UTC),
            source=source,
        )
    return sorted(result.values(), key=lambda s: (s.longitude_deg, s.name))


# --- places ---------------------------------------------------------------------------------------------


def _flag(row: list[str], index: int) -> bool:
    return len(row) > index and row[index] == "1"


def russian_names(rows: Iterable[list[str]]) -> dict[int, str]:
    """geonameid → Russian name from rows of the GeoNames alternate-names file (preferred, else first usable)."""
    best: dict[int, tuple[int, str]] = {}
    for row in rows:
        if len(row) < 4 or row[2] != "ru":
            continue
        if _flag(row, 6) or _flag(row, 7):  # разговорное, историческое
            continue
        rank = 0 if _flag(row, 4) else 1
        try:
            geoname_id = int(row[1])
        except ValueError:
            continue
        if geoname_id not in best or rank < best[geoname_id][0]:
            best[geoname_id] = (rank, row[3])
    return {k: v[1] for k, v in best.items()}


def countries_from_geonames(lines: Iterable[str], names_ru: dict[int, str]) -> list[Country]:
    """Countries of Europe, Asia and Africa from countryInfo.txt."""
    countries = []
    for line in lines:
        if line.startswith("#") or not line.strip():
            continue
        cols = line.rstrip("\n").split("\t")
        if len(cols) < 17 or cols[8] not in CONTINENTS:
            continue
        geoname_id = int(cols[16]) if cols[16].isdigit() else -1
        countries.append(Country(iso=cols[0], name=names_ru.get(geoname_id, cols[4]), name_en=cols[4], continent=cols[8]))
    return sorted(countries, key=lambda c: c.name)


def places_from_geonames(lines: Iterable[str], countries: set[str], names_ru: dict[int, str]) -> list[Place]:
    """Cities from cities15000.txt that belong to the given countries."""
    places = []
    for cols in csv.reader(lines, delimiter="\t", quoting=csv.QUOTE_NONE):
        if len(cols) < 17 or cols[8] not in countries:
            continue
        try:
            geoname_id = int(cols[0])
            elevation = float(cols[15]) if cols[15] else (float(cols[16]) if cols[16] else None)
            places.append(
                Place(
                    geoname_id=geoname_id,
                    country_iso=cols[8],
                    name=names_ru.get(geoname_id, cols[1]),
                    name_en=cols[1],
                    latitude_deg=float(cols[4]),
                    longitude_deg=float(cols[5]),
                    elevation_m=elevation if elevation is not None and elevation > -500 else None,
                    population=int(cols[14] or 0),
                )
            )
        except ValueError:
            continue
    return places


# --- download / CLI --------------------------------------------------------------------------------------


def _fetch(url: str) -> bytes:
    with urlopen(Request(url, headers={"User-Agent": "SatCom catalog import"}), timeout=120) as response:  # noqa: S310
        return bytes(response.read())


def extract_language_names(lines: Iterable[str], language: str = "ru") -> list[str]:
    """Rows of the GeoNames alternate-names file that carry a name in the given language."""
    return [line for line in lines if line.split("\t", 3)[2:3] == [language]]


def _download(remote: str, target: Path) -> None:
    target.write_bytes(_fetch(GEONAMES_URL + remote))


def _geonames_dir(directory: Path) -> None:
    """Download the GeoNames files into `directory` unless they are already there."""
    directory.mkdir(parents=True, exist_ok=True)
    if not (directory / "countryInfo.txt").exists():
        _download("countryInfo.txt", directory / "countryInfo.txt")
    if not (directory / "cities15000.txt").exists():
        archive = directory / "cities15000.zip"
        _download("cities15000.zip", archive)
        with zipfile.ZipFile(archive) as z:
            (directory / "cities15000.txt").write_bytes(z.read("cities15000.txt"))
        archive.unlink()
    if not (directory / "RU.txt").exists():
        # Русские названия есть только в общем файле альтернативных имён (около 200 МБ в архиве): оставляем из него русские строки
        archive = directory / "alternateNamesV2.zip"
        _download("alternateNamesV2.zip", archive)
        with zipfile.ZipFile(archive) as z, z.open("alternateNamesV2.txt") as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8")
            (directory / "RU.txt").write_text("".join(extract_language_names(text, "ru")), encoding="utf-8")
        archive.unlink()


SessionFactory = Callable[[], Session]


def import_satellites(session_factory: SessionFactory, source: Path | None = None) -> int:
    from app.infrastructure.db.catalog_repository import SqlAlchemySatelliteCatalog

    raw = source.read_bytes() if source else _fetch(CELESTRAK_GEO_URL)
    satellites = satellites_from_celestrak(json.loads(raw))
    with session_factory() as session:
        return SqlAlchemySatelliteCatalog(session).replace_all(satellites)


def import_places(session_factory: SessionFactory, directory: Path) -> int:
    from app.infrastructure.db.catalog_repository import SqlAlchemyPlaceCatalog

    _geonames_dir(directory)
    with (directory / "RU.txt").open(encoding="utf-8") as handle:
        names_ru = russian_names(csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE))
    countries = countries_from_geonames((directory / "countryInfo.txt").read_text(encoding="utf-8").splitlines(), names_ru)
    with (directory / "cities15000.txt").open(encoding="utf-8") as handle:
        places = places_from_geonames(handle, {c.iso for c in countries}, names_ru)
    with session_factory() as session:
        return SqlAlchemyPlaceCatalog(session).replace_all([c for c in countries if any(p.country_iso == c.iso for p in places)], places)


def main(argv: list[str]) -> int:
    from app.infrastructure.db.session import get_engine

    if len(argv) < 2 or argv[1] not in ("satellites", "places"):
        print(__doc__)
        return 2
    def factory() -> Session:
        return Session(get_engine())

    if argv[1] == "satellites":
        print(f"Satellites imported: {import_satellites(factory, Path(argv[2]) if len(argv) > 2 else None)}")
    else:
        print(f"Places imported: {import_places(factory, Path(argv[2]) if len(argv) > 2 else Path('data/geonames'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
