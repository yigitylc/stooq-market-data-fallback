from scripts.build_symbol_catalog import aliases, display_symbol


def test_us_equity_display_symbol():
    assert display_symbol("aapl.us", "equity") == "AAPL"
    assert display_symbol("brk.b.us", "equity") == "BRK-B"


def test_crypto_aliases():
    assert aliases("ada.v", "crypto") == ("ADA", "ADA-USD", "ada.v")


def test_fx_aliases():
    assert aliases("eurusd", "fx") == ("EUR/USD", "EURUSD", "EURUSD=X")
