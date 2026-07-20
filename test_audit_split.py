
import sys
from pathlib import Path

# Add the root directory to sys.path
BASE_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = BASE_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from parser import split_listings, parse_listing

multi_listing_text = """
HjemLejlighederKøbenhavn1 værelsesFrederiksberg
1 værelses lejlighed på 26 m²
Sagsnr.
5606747
--- some filler ---
HjemLejlighederKøbenhavn2 værelsesValby
2 værelses lejlighed på 50 m²
Sagsnr.
9999999
--- some filler ---
"""

print("--- Testing split_listings ---")
blocks = split_listings(multi_listing_text)
print(f"Found {len(blocks)} blocks.")
for i, block in enumerate(blocks):
    print(f"Block {i+1} first line: {block.splitlines()[0]}")
    parsed = parse_listing(block)
    print(f"  Parsed Case: {parsed.get('case_number')}")

# Test case with related listings (potential bug)
junk_listing_text = """
HjemLejlighederKøbenhavn1 værelsesFrederiksberg
1 værelses lejlighed på 26 m²
Sagsnr.
5606747
Andre boliger i København
HjemLejlighederKøbenhavn2 værelsesValby
Sagsnr. 1234567
"""
print("\n--- Testing split_listings with related listings ---")
blocks = split_listings(junk_listing_text)
print(f"Found {len(blocks)} blocks.")
for i, block in enumerate(blocks):
    print(f"Block {i+1} summary: {block[:50]}...")
    parsed = parse_listing(block)
    print(f"  Parsed Case: {parsed.get('case_number')}")
