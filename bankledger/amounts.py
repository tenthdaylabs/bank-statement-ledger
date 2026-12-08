"""Money as whole paise, read from the way Indian bank statements print it, and written back the same way."""
from __future__ import annotations

import re
from dataclasses import dataclass

_AMOUNT = re.compile(
    r"^(?P<lead>[-(]*)\s*(?:(?:rs\.?|inr|₹)\s*)?(?P<num>\d{1,3}(?:,\d{2,3})+|\d+)\.(?P<dec>\d{2})(?P<trail>\)?)"
    r"\s*(?P<mark>dr|cr)?\.?(?P<trail2>\)?)$",
    re.I,
)
_MARK = re.compile(r"^\(?(dr|cr)\.?\)?$", re.I)


@dataclass(frozen=True)
class Amount:
    paise: int          # always positive
    negative: bool      # a leading minus or brackets
    mark: str           # "dr", "cr" or ""

    @property
    def signed(self) -> int:
        """Positive or negative paise: Dr, a minus or brackets make it negative."""
        return -self.paise if (self.negative or self.mark == "dr") else self.paise


def parse_amount(text: str) -> Amount | None:
    """'1,23,456.78' 'Rs. 450.00' '(4,500.00)' '-12.00' '12,500.00 Dr' '1,23,456.78Cr' -> Amount. Anything else -> None.

    Two decimal places are required, so reference and cheque numbers are never read as money.
    """
    t = (text or "").strip().replace("−", "-")
    if not t:
        return None
    m = _AMOUNT.match(t)
    if not m:
        return None
    lead, trail = m.group("lead"), (m.group("trail") or "") + (m.group("trail2") or "")
    if lead.count("(") != trail.count(")") or lead.count("(") > 1 or lead.count("-") > 1:
        return None
    paise = int(m.group("num").replace(",", "")) * 100 + int(m.group("dec"))
    return Amount(paise, "(" in lead or "-" in lead, (m.group("mark") or "").lower())


def parse_mark(text: str) -> str:
    """A Dr/Cr column on its own: 'Dr' 'CR' '(Cr)' -> 'dr' / 'cr', else ''."""
    m = _MARK.match((text or "").strip())
    return m.group(1).lower() if m else ""


def looks_like_amount(text: str) -> bool:
    return parse_amount(text) is not None


def indian(paise: int | None, blank: str = "") -> str:
    """12345678 -> '1,23,456.78'. Negative values get a leading minus."""
    if paise is None:
        return blank
    sign = "-" if paise < 0 else ""
    p = abs(int(paise))
    rupees, ps = divmod(p, 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"{sign}{s}.{ps:02d}"


def plain(paise: int | None) -> str:
    """12345678 -> '123456.78' for CSV and XML."""
    if paise is None:
        return ""
    sign = "-" if paise < 0 else ""
    r, p = divmod(abs(int(paise)), 100)
    return f"{sign}{r}.{p:02d}"
