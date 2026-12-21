"""The tickers offered as buttons on the Shapes page, in the order they are shown."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Stock:
    ticker: str  # as Yahoo has it
    label: str
    name: str
    unavailable: str | None = None  # why it can't be picked


def _stock(ticker: str, name: str, label: str | None = None, unavailable: str | None = None) -> Stock:
    return Stock(ticker, label or ticker, name, unavailable)


STOCKS = [
    _stock("TTD", "The Trade Desk"),
    _stock("ASAN", "Asana"),
    _stock("TEAM", "Atlassian"),
    _stock("PLTR", "Palantir"),
    _stock("FVRR", "Fiverr"),
    _stock("CHGG", "Chegg"),
    _stock("TSLA", "Tesla"),
    _stock("NVDA", "Nvidia"),
    _stock("AMZN", "Amazon"),
    _stock("META", "Meta"),
    _stock("NFLX", "Netflix"),
    _stock("MSFT", "Microsoft"),
    _stock("AAPL", "Apple"),
    _stock("ORCL", "Oracle"),
    _stock("ALAB", "Astera Labs"),
    _stock("RKLB", "Rocket Lab"),
    _stock("APP", "AppLovin"),
    _stock("GTLB", "GitLab"),
    _stock("DUOL", "Duolingo"),
    _stock("MNDY", "Monday.com"),
    _stock("SNDK", "SanDisk"),
    _stock("BRK-B", "Berkshire Hathaway", "BRK.B"),
    _stock("GOOG", "Google"),
    _stock("CBRS", "Cerebras"),
    _stock("MRNA", "Moderna"),
    _stock("TWST", "Twist Bioscience"),
    _stock("CRSP", "CRISPR Therapeutics"),
    _stock("FIG", "Figma"),
    _stock("CSU", "CSU"),
    _stock("CRWV", "CoreWeave"),
    _stock("COUR", "Coursera"),
    _stock("TEM", "Tempus AI"),
    _stock("IOT", "Samsara"),
    _stock("HOOD", "Robinhood"),
    _stock("SPCX", "SpaceX"),
    _stock("ANT", "ANT", unavailable="Too new: the shapes need 60 bars"),
    _stock("XYZ", "Block"),
    _stock("FOUR", "Shift4"),
    _stock("COMP", "Compass"),
    _stock("AVAV", "AeroVironment"),
    _stock("KO", "Coca-Cola"),
    _stock("SNOW", "Snowflake"),
    _stock("MU", "Micron"),
    _stock("AMD", "AMD"),
    _stock("PYPL", "PayPal"),
    _stock("WMT", "Walmart"),
    _stock("RIVN", "Rivian"),
    _stock("RDDT", "Reddit"),
    _stock("INTC", "Intel"),
    _stock("AAOI", "Applied Optoelectronics"),
    _stock("SNAP", "Snap"),
    _stock("MDB", "MongoDB"),
    _stock("QQQ", "Nasdaq 100 fund"),
    _stock("SPY", "S&P 500 fund"),
    _stock("GLD", "Gold, by the GLD fund: Yahoo has no XAU/USD", "GOLD"),
    _stock("BTC-USD", "Bitcoin", "BTC"),
    _stock("ETH-USD", "Ethereum", "ETH"),
    _stock("XRP-USD", "XRP", "XRP"),
    _stock("DOGE-USD", "Dogecoin", "DOGE"),
    _stock("WFTM-USD", "Fantom", "FTM"),
    _stock("LINK-USD", "Chainlink", "LINK", unavailable="Turned off"),
]
