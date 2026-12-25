from app.models.ipo import Ipo
from app.repositories.ipo_repository import IpoRepository

# The companies the table is given: ticker, company, date, precision, logo.
DEFAULT_IPOS = [
    ("PG", "Procter & Gamble", "1890-01-01", "year", "PG.svg"),
    ("IBM", "IBM", "1915-11-11", "day", "IBM.svg"),
    ("KO", "Coca-Cola", "1919-09-05", "day", "KO.svg"),
    ("MCD", "McDonald's", "1965-04-21", "day", "MCD.png"),
    ("WMT", "Walmart", "1970-10-01", "day", "WMT.png"),
    ("INTC", "Intel", "1971-10-13", "day", "INTC.png"),
    ("MSFT", "Microsoft", "1986-03-13", "day", "MSFT.png"),
    ("QCOM", "Qualcomm", "1991-12-13", "month", "QCOM.png"),
    ("AMZN", "Amazon", "1997-05-15", "day", "AMZN.png"),
    ("NVDA", "Nvidia", "1999-01-22", "day", "NVDA.png"),
    ("NFLX", "Netflix", "2002-05-23", "day", "NFLX.png"),
    ("CRM", "Salesforce", "2004-06-23", "day", "CRM.png"),
    ("CSU", "Constellation Software", "2006-05-18", "month", "CSU.png"),
    ("TSLA", "Tesla", "2010-06-29", "day", "TSLA.png"),
    ("TTD", "The Trade Desk", "2016-09-21", "day", "TTD.png"),
]


class IpoService:
    def __init__(self, repository: IpoRepository):
        self.repository = repository

    def get_ipos(self) -> list[Ipo]:
        """Every IPO, oldest first; any company above that the table lacks is added first."""
        known = {row.ticker for row in self.repository.all()}
        missing = [
            Ipo(ticker=ticker, company=company, date=date, precision=precision, logo=logo)
            for ticker, company, date, precision, logo in DEFAULT_IPOS
            if ticker not in known
        ]
        if missing:
            self.repository.add(missing)
        return self.repository.all()
