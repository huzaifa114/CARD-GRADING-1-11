from app.domain.metadata.cdp import CDPCSVImporter
from app.domain.metadata.kronozio import KronozioCSVImporter


def test_kronozio_importer():
    csv_content = b"Player,Year,Set,Card #,Kronozio ID\nLeBron James,2003,Topps,221,12345"
    # KronozioImporter has default mapping if none provided?
    # Actually I made it mandatory in base but subclasses might provide defaults.
    # Let's check kronozio.py
    importer = KronozioCSVImporter()
    results = importer.process(csv_content)

    assert len(results) == 1
    assert results[0]["player_name"] == "LeBron James"
    assert results[0]["external_id"] == "12345"
    assert results[0]["year"] == "2003"


def test_cdp_importer():
    csv_content = (
        b"Player Name,Year,Set Name,Card Number,CDP ID\nMichael Jordan,1986,Fleer,57,CDP999"
    )
    importer = CDPCSVImporter()
    results = importer.process(csv_content)

    assert len(results) == 1
    assert results[0]["player_name"] == "Michael Jordan"
    assert results[0]["external_id"] == "CDP999"


def test_csv_injection_in_import():
    csv_content = b"Player,Year,Set,Card #,Kronozio ID\n=SUM(A1),2023,Panini,1,666"
    importer = KronozioCSVImporter()
    results = importer.process(csv_content)

    assert results[0]["player_name"] == "'=SUM(A1)"
