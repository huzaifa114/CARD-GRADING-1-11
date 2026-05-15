from app.core.security_utils import sanitize_csv_value


def test_sanitize_csv_value():
    assert sanitize_csv_value("normal") == "normal"
    assert sanitize_csv_value("=cmd") == "'=cmd"
    assert sanitize_csv_value("+plus") == "'+plus"
    assert sanitize_csv_value("-minus") == "'-minus"
    assert sanitize_csv_value("@at") == "'@at"
    assert sanitize_csv_value(123) == 123
    assert sanitize_csv_value(None) is None
