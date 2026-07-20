import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.parser import parse_listing


def test_free_contact_detected_from_cleaned_listing_text():
    raw_text = """
    HjemLejligheder
    1 værelses lejlighed på 26 m²
    C.F. Richs Vej, 2000 København, Frederiksberg
    Detaljer om bolig
    Sagsnr.
    12345
    Ledig fra
    Snarest muligt
    Fri kontakt
    Om udlejeren
    Valideret af SourceProvider
    """

    parsed = parse_listing(raw_text)

    assert parsed["free_contact"] == 1


def test_generic_contact_cta_does_not_infer_paid_or_free_contact():
    raw_text = """
    HjemLejligheder
    1 værelses lejlighed på 26 m²
    C.F. Richs Vej, 2000 København, Frederiksberg
    Detaljer om bolig
    Sagsnr.
    12345
    Ledig fra
    Snarest muligt
    Skriv til udlejer
    Om udlejeren
    Valideret af SourceProvider
    """

    parsed = parse_listing(raw_text)

    assert parsed["free_contact"] is None


def test_kobenhavn_districts_are_normalized_to_canonical_ids():
    raw_text = """
    HjemLejligheder
    2 værelses lejlighed på 40 m²
    Blegdamsvej 1
    2100 København Ø
    Detaljer om bolig
    Sagsnr.
    20001
    """

    parsed = parse_listing(raw_text)

    assert parsed["city"] == "København"
    assert parsed["area"] == "copenhagen_o"


def test_frederiksberg_variants_normalize_to_frederiksberg():
    raw_text = """
    HjemLejligheder
    2 værelses lejlighed på 40 m²
    Falkoner Alle 1
    2000 Frederiksberg C
    Detaljer om bolig
    Sagsnr.
    20002
    """

    parsed = parse_listing(raw_text)

    assert parsed["area"] == "frederiksberg"


def test_unknown_area_is_preserved_for_database_driven_matching():
    raw_text = """
    HjemLejligheder
    2 værelses lejlighed på 40 m²
    Examplevej 1
    4000 Roskilde
    Detaljer om bolig
    Sagsnr.
    20003
    Din søgning:
    Roskilde, Midtbyen, Lejligheder
    """

    parsed = parse_listing(raw_text)

    assert parsed["area"] == "midtbyen"


def test_current_sourceprovider_header_keeps_address_and_external_area():
    raw_text = """
    Hjem
    Rækkehuse
    København
    2 værelses rækkehus på 49 m²
    Lundtoftevej, 2800 København, Kongens Lyngby
    Gem
    Detaljer om bolig
    Boligtype
    Rækkehus
    Sagsnr.
    5570335
    """

    parsed = parse_listing(raw_text)

    assert parsed["address"] == "Lundtoftevej"
    assert parsed["postal_code"] == "2800"
    assert parsed["city"] == "København"
    assert parsed["area"] == "kongens lyngby"


def test_description_fills_explicit_missing_amenities():
    raw_text = """
    Hjem
    2 værelses lejlighed på 50 m²
    Examplevej, 2000 København, Frederiksberg
    Der er opvaskemaskine og egen altan. Ejendommen har elevator.
    Detaljer om bolig
    Boligtype
    Lejlighed
    Opvaskemaskine
    Ikke angivet
    Altan/terrasse
    Ikke angivet
    Elevator
    Ikke angivet
    Sagsnr.
    20004
    """

    parsed = parse_listing(raw_text)

    assert parsed["dishwasher"] == 1
    assert parsed["balcony"] == 1
    assert parsed["elevator"] == 1


def test_description_does_not_turn_ambiguous_or_negative_text_into_positive():
    raw_text = """
    Hjem
    2 værelses lejlighed på 50 m²
    Examplevej, 2000 København, Frederiksberg
    Mulighed for opvaskemaskine. De fleste boliger har altan.
    Kæledyr er ikke tilladt.
    Detaljer om bolig
    Boligtype
    Lejlighed
    Opvaskemaskine
    Ikke angivet
    Altan/terrasse
    Ikke angivet
    Husdyr tilladt
    Ikke angivet
    Sagsnr.
    20005
    """

    parsed = parse_listing(raw_text)

    assert parsed["dishwasher"] is None
    assert parsed["balcony"] is None
    assert parsed["pets_allowed"] == 0


def test_source_age_is_parsed_from_sourceprovider_header():
    raw_text = """
    Hjem
    2 værelses lejlighed på 50 m²
    Examplevej, 2000 København, Frederiksberg
    3 timer siden
    Detaljer om bolig
    Boligtype
    Lejlighed
    Sagsnr.
    20006
    """

    parsed = parse_listing(raw_text)

    assert parsed["source_age_minutes"] == 180
