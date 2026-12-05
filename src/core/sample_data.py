import io
import pandas as pd
from core.categoriser import categorise_transactions
from core.normaliser import normalise_ledgers
from core.validator import validate_uploaded_files

class _MemoryCsvFile:
    """Lightweight wrapper simulating an uploaded CSV file with distinct schema and sign formatting."""

    def __init__(self, name: str, csv_text: str):
        self.name = name
        self._bytes = csv_text.encode("utf-8")
        self.size = len(self._bytes)

    def getvalue(self) -> bytes:
        return self._bytes

def load_demo_dataset():
    """Simulates 3 raw CSV exports with clearly different schemas and realistic NYC spending ratios."""

    cc1_csv = """Date,Description,Amount
2026-01-02,APARTMENT RENT PAYMENT,3450.00
2026-01-04,VERIZON WIRELESS,95.00
2026-01-05,CON EDISON ELECTRIC,132.40
2026-01-07,TRADER JOE'S #104,248.50
2026-01-15,CRUNCH FITNESS,89.00
2026-01-18,NETFLIX.COM,22.99
2026-01-21,WHOLE FOODS MARKET,215.40
2026-01-25,AUTOPAY PAYMENT THANK YOU,-4253.29
2026-02-02,APARTMENT RENT PAYMENT,3450.00
2026-02-04,VERIZON WIRELESS,95.00
2026-02-05,CON EDISON ELECTRIC,128.60
2026-02-08,TARGET,234.80
2026-02-15,CRUNCH FITNESS,89.00
2026-02-18,NETFLIX.COM,22.99
2026-02-22,TRADER JOE'S #104,226.10
2026-03-02,APARTMENT RENT PAYMENT,3450.00
2026-03-04,VERIZON WIRELESS,95.00
2026-03-05,CON EDISON ELECTRIC,118.10
2026-03-09,TRADER JOE'S #104,232.80
2026-03-15,CRUNCH FITNESS,89.00
2026-03-18,NETFLIX.COM,22.99
2026-03-23,WHOLE FOODS MARKET,198.50
2026-04-02,APARTMENT RENT PAYMENT,3450.00
2026-04-04,VERIZON WIRELESS,95.00
2026-04-05,CON EDISON ELECTRIC,112.90
2026-04-10,WHOLE FOODS MARKET,264.20
2026-04-15,CRUNCH FITNESS,89.00
2026-04-18,NETFLIX.COM,22.99
2026-04-24,TRADER JOE'S #104,219.40
2026-05-02,APARTMENT RENT PAYMENT,3450.00
2026-05-04,VERIZON WIRELESS,95.00
2026-05-05,CON EDISON ELECTRIC,116.40
2026-05-08,TRADER JOE'S #104,254.30
2026-05-15,CRUNCH FITNESS,89.00
2026-05-18,NETFLIX.COM,22.99
2026-05-21,WHOLE FOODS MARKET,212.60
2026-06-02,APARTMENT RENT PAYMENT,3450.00
2026-06-04,VERIZON WIRELESS,95.00
2026-06-05,CON EDISON ELECTRIC,138.80
2026-06-07,ASTOR WINES & SPIRITS,142.00
2026-06-15,CRUNCH FITNESS,89.00
2026-06-18,NETFLIX.COM,22.99
2026-06-22,TRADER JOE'S #104,246.70
"""

    cc2_csv = """Transaction Date,Merchant,Bank Category,Amount
01/08/2026,OMNY PYG MTA,Travel,-3.00
01/09/2026,OMNY PYG MTA,Travel,-3.00
01/14/2026,BISTRO LE RELAIS,Dining,-185.00
01/19/2026,SHELL OIL,Gas,-52.80
01/21/2026,UNIQLO SOHO,Shopping,-245.00
01/25/2026,UBER TRIP,Travel,-48.50
02/05/2026,ONLINE PAYMENT THANK YOU,Payment,537.30
02/11/2026,OMNY PYG MTA,Travel,-3.00
02/12/2026,OMNY PYG MTA,Travel,-3.00
02/14/2026,GRAMERCY TAVERN,Dining,-265.00
02/17/2026,SHELL OIL,Gas,-46.20
02/20/2026,CARNEGIE HALL TICKETS,Entertainment,-240.00
02/24/2026,CVS PHARMACY,Health,-68.40
03/12/2026,DENTAL CLINIC CHECKUP,Health,-145.00
03/16/2026,PATAGONIA SOHO,Shopping,-310.00
03/26/2026,DELTA AIR LINES,Travel,-540.00
03/27/2026,CLIPPER TRANSIT,Travel,-2.50
03/28/2026,MARRIOTT UNION SQUARE,Travel,-980.00
03/29/2026,CLIPPER TRANSIT,Travel,-4.05
03/29/2026,SFMOMA MUSEUM,Entertainment,-45.00
04/08/2026,OMNY PYG MTA,Travel,-3.00
04/12/2026,SEPHORA,Shopping,-218.00
04/26/2026,SEPHORA,Shopping,68.00
04/22/2026,UBER EATS,Dining,-142.50
04/28/2026,CARD ANNUAL FEE,Fees,-95.00
05/03/2026,UNITED AIRLINES,Travel,-420.00
05/09/2026,UNITED AIRLINES,Travel,420.00
05/11/2026,OMNY PYG MTA,Travel,-3.00
05/15/2026,BROADWAY TICKETS,Entertainment,-285.00
05/19/2026,CITYMD URGENT CARE,Health,-110.00
05/23/2026,LYFT RIDE,Travel,-64.80
06/10/2026,OMNY PYG MTA,Travel,-3.00
06/14/2026,RESTAURANT DANIEL,Dining,-290.00
06/18/2026,APPLE STORE,Shopping,-349.00
06/21/2026,AMC LINCOLN SQUARE,Entertainment,-54.00
"""

    debit_csv = """Post Date,Payee,Debit,Credit
2026-01-10,AUTO LOAN INSTALLMENT,385.00,
2026-01-12,SWEETGREEN,42.50,
2026-01-14,GEICO AUTO INSURANCE,165.00,
2026-02-10,AUTO LOAN INSTALLMENT,385.00,
2026-02-14,GEICO AUTO INSURANCE,165.00,
2026-03-10,STARBUCKS,28.40,
2026-04-16,LOCAL BAKERY CAFE,46.50,
2026-05-27,USPS POSTAGE,24.50,
2026-06-25,CHIPOTLE,38.60,
"""

    demo_files = [
        _MemoryCsvFile("credit_card_1.csv", cc1_csv),
        _MemoryCsvFile("credit_card_2.csv", cc2_csv),
        _MemoryCsvFile("debit_card.csv", debit_csv),
    ]

    is_valid, parsed_dfs = validate_uploaded_files(demo_files)
    if not is_valid:
        raise ValueError(f"Demo validation failed: {parsed_dfs}")

    normalised = normalise_ledgers(parsed_dfs)
    categorised = categorise_transactions(normalised, home_city="New York", home_state="New York")

    demo_previews = {
        "Card 1 · Positive Spend": pd.read_csv(io.StringIO(cc1_csv)).head(4),
        "Card 2 · Negative Spend": pd.read_csv(io.StringIO(cc2_csv)).head(4),
        "Debit Card · Split Columns": pd.read_csv(io.StringIO(debit_csv)).head(4),
    }

    return categorised, "New York", "New York", demo_previews
