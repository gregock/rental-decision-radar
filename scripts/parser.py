import re
from typing import Any, Optional, Union, Tuple, List, Dict

LABEL_PATTERNS = {
    "case_number": [r"sagsnr\.?", r"case\s*(?:no\.?|number)"],
    "housing_type": [r"boligtype", r"housing type"],
    "sqm": [r"størrelse", r"size", r"area"],
    "rooms": [r"værelser", r"rooms"],
    "floor_label": [r"etage", r"floor"],
    "furnished": [r"møbleret", r"furnished"],
    "shareable": [r"delevenlig", r"shareable"],
    "pets_allowed": [r"husdyr tilladt", r"pets allowed"],
    "elevator": [r"elevator"],
    "senior_friendly": [r"seniorvenlig", r"senior friendly"],
    "student_only": [r"kun for studerende", r"(?:only )?for students only"],
    "balcony": [r"altan/terrasse", r"balcony/terrace", r"altan"],
    "parking": [r"parkering", r"parking"],
    "dishwasher": [r"opvaskemaskine", r"dishwasher"],
    "washing_machine": [r"vaskemaskine", r"washing machine"],
    "dryer": [r"tørretumbler", r"tumble dryer"],
    "charging_station": [r"ladestander", r"charging station"],
    "lease_period": [r"lejeperiode", r"rental period", r"lease period"],
    "available_from": [r"ledig fra", r"available from"],
    "monthly_rent": [r"månedlig leje", r"monthly rent"],
    "aconto": [r"månedlig aconto", r"aconto", r"monthly installment", r"utilities"],
    "deposit": [r"depositum", r"deposit"],
    "prepaid_rent": [r"forudbetalt husleje", r"prepaid rent"],
    "move_in_price": [r"indflytningspris", r"move-in price"],
}

BOOL_FIELDS = {
    "furnished",
    "shareable",
    "pets_allowed",
    "elevator",
    "senior_friendly",
    "student_only",
    "balcony",
    "parking",
    "dishwasher",
    "washing_machine",
    "dryer",
    "charging_station",
}

DESCRIPTION_FEATURE_PATTERNS = {
    "balcony": r"\b(?:altan|terrasse)\b",
    "dishwasher": r"\bopvaskemaskine\b",
    "elevator": r"\belevator\b",
    "parking": r"\bparkering\b",
    "pets_allowed": r"\b(?:kæledyr|husdyr)\b",
    "furnished": r"\bmøbleret\b",
    "washing_machine": r"\bvaskemaskine\b",
    "dryer": r"\btørretumbler\b",
    "charging_station": r"\bladestander\b",
}

DESCRIPTION_NEGATION_PATTERN = re.compile(
    r"\b(?:ingen|uden|ikke|nej|forbudt|tilladt ikke|må ikke|kan ikke)\b",
    re.IGNORECASE,
)
DESCRIPTION_UNCERTAINTY_PATTERN = re.compile(
    r"\b(?:de fleste|nogle|mulighed|muligheder|kan få|tilvalg|forberedt)\b",
    re.IGNORECASE,
)

START_MARKERS = [
    "HjemLejligheder",
    "HomeApartments",
    "Detaljer om bolig",
    "Details about the property",
]

END_MARKERS = [
    "Andre boliger i",
    "Other accommodations in",
    "Popular searches",
    "Populære søgninger",
    "Om udlejeren",
    "About the landlord",
    "DOWNLOAD APP",
    "HENT APP",
]

ADDRESS_PATTERN = re.compile(
    r"(?P<address>.*?),\s*(?P<postal_code>\d{4})\s+(?P<city>[^,\n-]+)(?:,\s*(?P<area>[^-\n]+))?(?:\s*-\s*(?P<floor>.*))?$",
    re.IGNORECASE,
)
POSTAL_CITY_PATTERN = re.compile(
    r"^(?P<postal_code>\d{4})\s+(?P<city>[^,\n]+?)(?:,\s*(?P<area>[^-\n]+))?(?:\s*-\s*(?P<floor>.*))?$",
    re.IGNORECASE,
)
DISTRICT_CITY_PATTERN = re.compile(r"^(?P<base>København|Copenhagen)\s+[A-ZÆØÅ]{1,3}$", re.IGNORECASE)
ADDRESS_LINE_PATTERN = re.compile(
    r"^[A-Za-zÆØÅæøå0-9.\-/' ]+$"
)

CANONICAL_AREA_ALIASES = {
    "frederiksberg": "frederiksberg",
    "frederiksberg c": "frederiksberg",
    "valby": "valby",
    "vanløse": "vanlose",
    "vanlose": "vanlose",
    "brønshøj": "bronshoj",
    "bronshoj": "bronshoj",
    "nordvest": "nordvest",
    "københavn nv": "copenhagen_nv",
    "copenhagen nv": "copenhagen_nv",
    "københavn k": "copenhagen_k",
    "copenhagen k": "copenhagen_k",
    "indre by": "copenhagen_k",
    "københavn n": "copenhagen_n",
    "copenhagen n": "copenhagen_n",
    "nørrebro": "copenhagen_n",
    "norrebro": "copenhagen_n",
    "københavn ø": "copenhagen_o",
    "copenhagen ø": "copenhagen_o",
    "copenhagen o": "copenhagen_o",
    "østerbro": "copenhagen_o",
    "osterbro": "copenhagen_o",
    "københavn v": "copenhagen_v",
    "copenhagen v": "copenhagen_v",
    "vesterbro": "copenhagen_v",
    "københavn s": "copenhagen_s",
    "copenhagen s": "copenhagen_s",
    "amager": "copenhagen_s",
    "amagerbro": "copenhagen_s",
    "københavn sv": "copenhagen_sv",
    "copenhagen sv": "copenhagen_sv",
    "sydhavnen": "copenhagen_sv",
}


CANONICAL_HOUSING_TYPES = {
    "lejlighed": "apartment",
    "apartment": "apartment",
    "værelse": "room",
    "room": "room",
    "hus": "house",
    "villa": "house",
    "house": "house",
    "rækkehus": "townhouse",
    "townhouse": "townhouse",
}


def canonicalize_housing_type(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    normalized = normalize_whitespace(value).strip().lower()
    return CANONICAL_HOUSING_TYPES.get(normalized, normalized)


def normalize_whitespace(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")


def canonicalize_area(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    normalized = normalize_whitespace(value).strip().lower()
    normalized = re.sub(r"\s+", " ", normalized)
    if not normalized:
        return None
    # Keep known Copenhagen aliases stable, but do not discard new areas
    # introduced by SourceProvider outside the initial alias map.
    return CANONICAL_AREA_ALIASES.get(normalized, normalized)


def parse_int(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    match = re.search(r"\d+", value)
    return int(match.group(0)) if match else None


def parse_danish_money(value: Optional[str]) -> Optional[int]:
    if not value:
        return None

    normalized = normalize_whitespace(value).strip().lower()
    normalized = normalized.replace("kr.", "kr").replace("dkk", "kr")
    matches = re.findall(r"\d{1,3}(?:[.\s]\d{3})*(?:,\d{1,2})?|\d+(?:,\d{1,2})?", normalized)
    if len(matches) != 1:
        return None

    amount = matches[0]
    integer_part = amount.split(",", 1)[0]
    digits_only = re.sub(r"[^\d]", "", integer_part)
    if not digits_only:
        return None

    return int(digits_only)


def parse_float(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    cleaned = value.replace(",", ".").strip()
    match = re.search(r"\d+(?:\.\d+)?", cleaned)
    return float(match.group(0)) if match else None


def parse_bool(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    normalized = value.strip().lower()
    if normalized in {"ja", "yes"}:
        return 1
    if normalized in {"nej", "no"}:
        return 0
    return None


def parse_source_age_minutes(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    normalized = value.strip().lower()
    if re.search(r"\b(?:lige nu|just now|nu)\b", normalized):
        return 0
    match = re.search(
        r"(?P<number>\d+)\s*(?P<unit>min\.?|minutter?|time?r?|hours?|dage?|days?)\s+siden",
        normalized,
    )
    if not match:
        return None
    number = int(match.group("number"))
    unit = match.group("unit")
    if unit.startswith(("min",)):
        return number
    if unit.startswith(("time", "hour")):
        return number * 60
    return number * 24 * 60


def extract_source_age_minutes(cleaned: str) -> Optional[int]:
    for line in cleaned.splitlines():
        age = parse_source_age_minutes(line)
        if age is not None:
            return age
    return None


def extract_description(cleaned: str) -> str:
    """Return the listing description before SourceProvider's detail table."""
    lines = cleaned.splitlines()
    for index, line in enumerate(lines):
        if re.match(r"^\s*(?:Detaljer om bolig|Details about the property)\s*$", line, re.IGNORECASE):
            return "\n".join(lines[:index])
    return ""


def parse_description_bool(description: str, field: str) -> Optional[int]:
    """Infer only explicit, non-ambiguous feature statements from prose."""
    pattern = DESCRIPTION_FEATURE_PATTERNS.get(field)
    if not description or not pattern:
        return None

    for line in description.splitlines():
        normalized = line.strip().lower()
        if not normalized or not re.search(pattern, normalized, re.IGNORECASE):
            continue
        if DESCRIPTION_UNCERTAINTY_PATTERN.search(normalized):
            continue
        if DESCRIPTION_NEGATION_PATTERN.search(normalized):
            return 0
        return 1
    return None


def detect_free_contact(text: str) -> Optional[int]:
    lowered = normalize_whitespace(text).lower()
    if "skriv til udlejer - gratis" in lowered:
        return 1
    if re.search(r"(?m)^\s*fri kontakt\s*$", lowered):
        return 1

    return None


def parse_lease_period(value: Optional[str]) -> Tuple[Optional[str], Optional[int], Optional[int]]:
    if not value:
        return None, None, None
    normalized = value.strip().lower()
    if normalized in {"ubegrænset", "unlimited"}:
        return "unlimited", None, None
    range_match = re.search(r"(\d+)\s*-\s*(\d+)", normalized)
    if range_match:
        return "fixed", int(range_match.group(1)), int(range_match.group(2))
    plus_match = re.search(r"(\d+)\s*\+", normalized)
    if plus_match:
        return "fixed", int(plus_match.group(1)), None
    single_match = re.search(r"(\d+)\s*(?:måneder|months)", normalized)
    if single_match:
        months = int(single_match.group(1))
        return "fixed", months, months
    return normalized, None, None


def infer_area(city: Optional[str], address: Optional[str]) -> Optional[str]:
    if not city and not address:
        return None
    text = f"{city or ''} {address or ''}".lower()
    for alias, canonical in CANONICAL_AREA_ALIASES.items():
        if alias in text:
            return canonical
    return None


def clean_raw_text(raw_text: str) -> str:
    text = normalize_whitespace(raw_text).strip()
    start_positions = [text.find(marker) for marker in START_MARKERS if marker in text]
    header_match = re.search(r"(?m)^(?:Hjem|Home)\s*$", text)
    if header_match:
        start_positions.append(header_match.start())
    if start_positions:
        text = text[min(start_positions):]
    end_positions = [text.find(marker) for marker in END_MARKERS if marker in text]
    if end_positions:
        text = text[: min(end_positions)]
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_city_area(
    city: Optional[str], area: Optional[str]
) -> Tuple[Optional[str], Optional[str]]:
    city_value = (city or "").strip() or None
    area_value = (area or "").strip() or None

    if city_value and DISTRICT_CITY_PATTERN.match(city_value) and not area_value:
        base_match = DISTRICT_CITY_PATTERN.match(city_value)
        if base_match:
            area_value = city_value
            city_value = base_match.group("base")

    return city_value, canonicalize_area(area_value)


def parse_address_match(match: re.Match[str]) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str], Optional[str]]:
    city, area = normalize_city_area(match.group("city"), match.group("area"))
    return (
        match.group("address").strip(),
        match.group("postal_code").strip(),
        city,
        area,
        (match.group("floor") or "").strip() or None,
    )


def looks_like_address_line(line: str) -> bool:
    lowered = line.lower()
    if not line or len(line) < 3:
        return False
    if re.search(r"\b(?:sagsnr|case|månedlig|monthly|deposit|aconto|ledig|available|boligtype|housing)\b", lowered):
        return False
    if re.match(r"^\d{4}\s+", line):
        return False
    return bool(ADDRESS_LINE_PATTERN.match(line))


def extract_address(cleaned: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str], Optional[str]]:
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]

    for line in lines:
        line = line.strip()
        if not line:
            continue
        match = ADDRESS_PATTERN.match(line)
        if match:
            return parse_address_match(match)

        simple_match = re.match(
            r"(?P<address>.+?)\s+(?P<postal_code>\d{4})\s+(?P<city>[^,\n-]+?)(?:\s+(?P<area>[A-ZÆØÅ]{1,3}))?(?:\s*-\s*(?P<floor>.*))?$",
            line,
            re.IGNORECASE,
        )
        if simple_match:
            city, area = normalize_city_area(simple_match.group("city"), simple_match.group("area"))
            return (
                simple_match.group("address").strip(),
                simple_match.group("postal_code").strip(),
                city,
                area,
                (simple_match.group("floor") or "").strip() or None,
            )

    for index in range(len(lines) - 1):
        address_line = lines[index]
        postal_line = lines[index + 1]
        if not looks_like_address_line(address_line):
            continue
        postal_match = POSTAL_CITY_PATTERN.match(postal_line)
        if not postal_match:
            continue
        city, area = normalize_city_area(postal_match.group("city"), postal_match.group("area"))
        return (
            address_line,
            postal_match.group("postal_code").strip(),
            city,
            area,
            (postal_match.group("floor") or "").strip() or None,
        )
    return None, None, None, None, None


def extract_title(cleaned: str) -> Optional[str]:
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        if line.startswith(("HjemLejligheder", "HomeApartments")) and index + 1 < len(lines):
            next_line = lines[index + 1]
            if "m²" in next_line and (
                "lejlighed" in next_line.lower() or "apartment" in next_line.lower()
            ):
                return next_line
        if re.search(r"\d+\s*(?:vær(?:elses)?|room)", line, re.IGNORECASE) and (
            any(token in line.lower() for token in ("lejlighed", "apartment", "rækkehus", "townhouse", "hus", "house"))
        ):
            return line
        if "m²" in line and any(
            token in line.lower()
            for token in ("lejlighed", "apartment", "rækkehus", "townhouse", "hus", "house")
        ):
            return line
        if line.lower().startswith(("details about", "detaljer om")) and index > 0:
            return lines[index - 1]
    return lines[1] if len(lines) > 1 else (lines[0] if lines else None)


def extract_label_value(text: str, labels: List[str]) -> Optional[str]:
    for label in labels:
        pattern = re.compile(
            rf"(?:^|\n)\s*(?:{label})\s*(?:\n\s*|\s*:\s*|\s+)(?P<value>[^\n]+)",
            re.IGNORECASE,
        )
        matches = list(pattern.finditer(text))
        if matches:
            value = matches[-1].group("value").strip()
            value = re.sub(r"\s+", " ", value).strip(" -")
            if value:
                return value
    return None




def extract_search_city_area(text: str) -> Dict[str, Optional[str]]:
    patterns = [
        re.compile(r"Din søgning:\s*\n\s*([^,\n]+),\s*([^,\n]+),\s*[^\n]+", re.IGNORECASE),
        re.compile(r"Your search:\s*\n\s*([^,\n]+),\s*([^,\n]+),\s*[^\n]+", re.IGNORECASE),
    ]

    for pattern in patterns:
        match = pattern.search(text)
        if match:
            return {
                "city": match.group(1).strip(),
                "area": match.group(2).strip(),
            }

    return {"city": None, "area": None}


def parse_listing(raw_text: str) -> dict[str, Any]:
    cleaned = clean_raw_text(raw_text)
    description = extract_description(cleaned)
    address, postal_code, city, area_from_address, floor_from_address = extract_address(cleaned)
    lease_period = extract_label_value(cleaned, LABEL_PATTERNS["lease_period"])
    lease_type, lease_min_months, lease_max_months = parse_lease_period(lease_period)

    data: dict[str, Any] = {
        "id": None,
        "case_number": parse_int(extract_label_value(cleaned, LABEL_PATTERNS["case_number"])),
        "title": extract_title(cleaned),
        "address": address,
        "postal_code": postal_code,
        "city": city,
        "area": area_from_address,
        "housing_type": canonicalize_housing_type(extract_label_value(cleaned, LABEL_PATTERNS["housing_type"])),
        "sqm": parse_int(extract_label_value(cleaned, LABEL_PATTERNS["sqm"])),
        "rooms": parse_float(extract_label_value(cleaned, LABEL_PATTERNS["rooms"])),
        "floor_label": extract_label_value(cleaned, LABEL_PATTERNS["floor_label"]) or floor_from_address,
        "floor_number": None,
        "furnished": None,
        "shareable": None,
        "pets_allowed": None,
        "elevator": None,
        "senior_friendly": None,
        "student_only": None,
        "balcony": None,
        "parking": None,
        "dishwasher": None,
        "washing_machine": None,
        "dryer": None,
        "charging_station": None,
        "lease_type": lease_type,
        "lease_min_months": lease_min_months,
        "lease_max_months": lease_max_months,
        "available_from": extract_label_value(cleaned, LABEL_PATTERNS["available_from"]),
        "source_age_minutes": extract_source_age_minutes(cleaned),
        "monthly_rent": parse_danish_money(extract_label_value(cleaned, LABEL_PATTERNS["monthly_rent"])),
        "aconto": parse_danish_money(extract_label_value(cleaned, LABEL_PATTERNS["aconto"])),
        "total_monthly": None,
        "deposit": parse_danish_money(extract_label_value(cleaned, LABEL_PATTERNS["deposit"])),
        "prepaid_rent": parse_danish_money(extract_label_value(cleaned, LABEL_PATTERNS["prepaid_rent"])),
        "move_in_price": parse_danish_money(extract_label_value(cleaned, LABEL_PATTERNS["move_in_price"])),
        "free_contact": detect_free_contact(cleaned),
        "score": None,
        "raw_text": raw_text,
    }

    for field in BOOL_FIELDS:
        data[field] = parse_bool(extract_label_value(cleaned, LABEL_PATTERNS[field]))
        if data[field] is None:
            data[field] = parse_description_bool(description, field)

    floor_label = data.get("floor_label")
    if floor_label:
        normalized_floor = floor_label.lower()
        if "stuen" in normalized_floor or "stue" in normalized_floor or "ground" in normalized_floor:
            data["floor_number"] = 0
        else:
            match = re.search(r"\d+", floor_label)
            if match:
                data["floor_number"] = int(match.group(0))

    monthly_rent = data.get("monthly_rent")
    aconto = data.get("aconto")
    deposit = data.get("deposit")
    prepaid = data.get("prepaid_rent")

    if monthly_rent is not None:
        data["total_monthly"] = monthly_rent + (aconto or 0)
    else:
        data["total_monthly"] = None

    # Backfill move_in_price if missing but ALL components are present
    # Formula: move_in_price = deposit + prepaid_rent + monthly_rent + aconto
    if data.get("move_in_price") is None:
        if all(v is not None for v in [deposit, prepaid, monthly_rent, aconto]):
            data["move_in_price"] = deposit + prepaid + monthly_rent + aconto

    if data.get("case_number") is not None:
        data["case_number"] = str(data["case_number"])
        data["id"] = data["case_number"]


    search_parts = extract_search_city_area(cleaned)
    if not data.get("city") and search_parts["city"]:
        data["city"] = search_parts["city"]
    if not data.get("area") and search_parts["area"]:
        data["area"] = canonicalize_area(search_parts["area"])

    data["area"] = data.get("area") or infer_area(data.get("city"), data.get("address"))
    return data


def split_listings(raw_text: str) -> list[str]:
    text = normalize_whitespace(raw_text).strip()
    if not text:
        return []

    case_matches = list(
        re.finditer(r"(?:Sagsnr\.?|Case\s*(?:no\.?|number))\s*\n?\s*\d+", text, re.IGNORECASE)
    )
    if len(case_matches) <= 1:
        return [text]

    start_positions: list[int] = []
    for match in case_matches:
        block_start = text.rfind("HjemLejligheder", 0, match.start())
        if block_start == -1:
            block_start = text.rfind("HomeApartments", 0, match.start())
        if block_start == -1:
            block_start = match.start()
        if not start_positions or block_start > start_positions[-1]:
            start_positions.append(block_start)

    blocks: list[str] = []
    for index, start in enumerate(start_positions):
        end = start_positions[index + 1] if index + 1 < len(start_positions) else len(text)
        block = text[start:end].strip()
        if block:
            blocks.append(block)

    return blocks or [text]


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        content = open(sys.argv[1], encoding="utf-8").read()
        results = parse_listing(content)
        for key, value in results.items():
            if key != "raw_text":
                print(f"{key}: {value}")
