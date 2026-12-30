"""Numbers and dates: units, percentages, margin, tax, loan payments, working days and time zones. Pint knows the
units; the holidays library knows each country's public holidays."""

from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from projectx.spine.toolbox.engines import HOLIDAYS, PINT, PYTHON
from projectx.spine.toolbox.registry import Job, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import plural


def _d(value: float) -> Decimal:
    return Decimal(str(value))


def _show(value: Decimal, places: int = 2) -> str:
    try:
        rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return str(value)
    text = f"{rounded:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


class UnitsIn(Options):
    amount: float = opt(..., "How much")
    unit: str = opt(
        ...,
        "From",
        "km, mile, kg, pound, litre, gallon, degC, degF, hour, MB…",
        min_length=1,
        max_length=40,
        pattern=r"^[\w°µ/* ^.\-]+$",
    )
    into: str = opt(..., "Into", min_length=1, max_length=40, pattern=r"^[\w°µ/* ^.\-]+$")


@tool(
    "number.units",
    title="Convert units",
    blurb="Length, weight, volume, temperature, speed, area, time and file sizes, from one unit into another.",
    engine=PINT,
    options=UnitsIn,
    gives="text",
    keywords=("unit converter", "km to miles", "kg to lbs", "celsius", "fahrenheit", "inches", "cm"),
)
def units(job: Job, o: UnitsIn) -> Out:
    import pint

    registry = pint.UnitRegistry()
    try:
        result = registry.Quantity(o.amount, registry.parse_units(o.unit)).to(registry.parse_units(o.into))
    except pint.DimensionalityError:
        raise ToolError(f"“{o.unit}” and “{o.into}” measure different things, so one can't become the other.") from None
    except (pint.UndefinedUnitError, pint.errors.DefinitionSyntaxError, ValueError, AttributeError, TypeError):
        raise ToolError(
            "One of those units isn't known. Write it in English: metre, mile, kg, pound, litre, degC."
        ) from None
    value = _show(_d(float(result.magnitude)), 4)
    return Out(
        note=f"{_show(_d(o.amount), 4)} {o.unit} = {value} {o.into}",
        text=f"{value} {o.into}",
        data={"value": float(result.magnitude), "unit": o.into},
    )


class PercentIn(Options):
    work_out: Literal[
        "X% of Y", "X is what % of Y", "change from X to Y, in %", "Y plus X%", "Y minus X%"
    ] = opt("X% of Y", "Work out")  # fmt: skip
    x: float = opt(..., "X")
    y: float = opt(..., "Y")


@tool(
    "number.percent",
    title="Work out a percentage",
    blurb="A percentage of an amount, what share one number is of another, a rise or fall, a discount.",
    engine=PYTHON,
    options=PercentIn,
    gives="text",
    keywords=("percentage calculator", "percent change", "discount", "increase", "growth"),
)
def percent(job: Job, o: PercentIn) -> Out:
    x, y = _d(o.x), _d(o.y)
    try:
        if o.work_out == "X% of Y":
            said = f"{_show(x)}% of {_show(y)} is {_show(y * x / 100)}"
        elif o.work_out == "X is what % of Y":
            said = f"{_show(x)} is {_show(x / y * 100)}% of {_show(y)}"
        elif o.work_out == "change from X to Y, in %":
            change = (y - x) / abs(x) * 100
            said = f"From {_show(x)} to {_show(y)} is {'a rise' if change >= 0 else 'a fall'} of {_show(abs(change))}%"
        elif o.work_out == "Y plus X%":
            said = f"{_show(y)} plus {_show(x)}% is {_show(y * (1 + x / 100))}"
        else:
            said = f"{_show(y)} minus {_show(x)}% is {_show(y * (1 - x / 100))}"
    except (ZeroDivisionError, InvalidOperation):
        raise ToolError("That can't be worked out from zero.") from None
    return Out(note=said, text=said)


class MarginIn(Options):
    cost: float = opt(..., "What it costs you", ge=0)
    know: Literal["the price", "the margin I want"] = opt("the price", "You know")
    price: float = opt(0, "The price you charge", when={"know": "the price"}, ge=0)
    margin: float = opt(
        40,
        "Margin wanted, in %",
        "The share of the price that is profit.",
        when={"know": "the margin I want"},
        ge=0,
        lt=100,
    )


@tool(
    "number.margin",
    title="Margin, markup and price",
    blurb="From cost and price: the profit, the margin and the markup. Or the price to charge for the margin you want.",
    engine=PYTHON,
    options=MarginIn,
    gives="facts",
    keywords=("profit margin", "markup calculator", "pricing", "gross margin"),
)
def margin(job: Job, o: MarginIn) -> Out:
    cost = _d(o.cost)
    price = _d(o.price) if o.know == "the price" else cost / (1 - _d(o.margin) / 100)
    if price <= 0:
        raise ToolError("Give a price above zero.")
    profit = price - cost
    data = {
        "price": _show(price),
        "cost": _show(cost),
        "profit": _show(profit),
        "margin": f"{_show(profit / price * 100)}%",
        "markup": f"{_show(profit / cost * 100)}%" if cost else "—",
    }
    return Out(
        note=f"Price {data['price']}, profit {data['profit']}, margin {data['margin']}, markup {data['markup']}.",
        data=data,
    )


class TaxIn(Options):
    amount: float = opt(..., "Amount", ge=0)
    rate: float = opt(18, "Tax rate, in %", "GST, VAT or sales tax.", ge=0, le=100)
    amount_is: Literal["before tax", "with tax in it"] = opt("before tax", "The amount is")


@tool(
    "number.tax",
    title="Add or take off tax",
    blurb="GST, VAT or sales tax: the amount before tax, the tax, and the total, from either end.",
    engine=PYTHON,
    options=TaxIn,
    gives="facts",
    keywords=("gst calculator", "vat calculator", "sales tax", "inclusive", "exclusive", "reverse tax"),
)
def tax(job: Job, o: TaxIn) -> Out:
    amount, rate = _d(o.amount), _d(o.rate) / 100
    before = amount if o.amount_is == "before tax" else amount / (1 + rate)
    data = {
        "before_tax": _show(before),
        "tax": _show(before * rate),
        "with_tax": _show(before * (1 + rate)),
        "rate": f"{_show(_d(o.rate))}%",
    }
    return Out(note=f"{data['before_tax']} + {data['tax']} tax = {data['with_tax']}.", data=data)


class LoanIn(Options):
    amount: float = opt(..., "Amount borrowed", gt=0)
    yearly_rate: float = opt(..., "Interest a year, in %", ge=0, le=200)
    months: int = opt(..., "Months to repay", ge=1, le=600)


@tool(
    "number.loan",
    title="Monthly payment on a loan",
    blurb="The monthly payment (EMI), the interest in total and what is paid back in all.",
    engine=PYTHON,
    options=LoanIn,
    gives="facts",
    keywords=("emi calculator", "loan calculator", "mortgage", "instalment", "interest"),
)
def loan(job: Job, o: LoanIn) -> Out:
    amount, monthly_rate = _d(o.amount), _d(o.yearly_rate) / 1200
    if monthly_rate == 0:
        payment = amount / o.months
    else:
        growth = (1 + monthly_rate) ** o.months
        payment = amount * monthly_rate * growth / (growth - 1)
    total = payment * o.months
    data = {"each_month": _show(payment), "interest_in_all": _show(total - amount), "paid_back_in_all": _show(total)}
    return Out(
        note=f"{data['each_month']} a month for {o.months} months; {data['interest_in_all']} of it is interest.",
        data=data,
    )


def _holidays(country: str, years: set[int]) -> dict[dt.date, str]:
    if not country:
        return {}
    import holidays as holidays_lib

    try:
        return dict(holidays_lib.country_holidays(country.upper(), years=sorted(years)))
    except (NotImplementedError, KeyError):
        raise ToolError(f"“{country}” isn't a country code we know. Use two letters: IN, US, GB, AE, DE.") from None


def _works(day: dt.date, off: dict[dt.date, str]) -> bool:
    return day.weekday() < 5 and day not in off


class BetweenIn(Options):
    start: dt.date = opt(..., "From")
    end: dt.date = opt(..., "To")
    country: str = opt(
        "", "Country, for public holidays", "Two letters, such as IN, US, GB. Empty: weekends only.", max_length=2
    )


@tool(
    "date.between",
    title="Days between two dates",
    blurb="Days, weeks and working days from one date to another, leaving out weekends and public holidays.",
    engine=HOLIDAYS,
    options=BetweenIn,
    gives="facts",
    keywords=("date calculator", "working days", "business days", "how many days", "deadline"),
)
def between(job: Job, o: BetweenIn) -> Out:
    a, b = sorted((o.start, o.end))
    if (b - a).days > 366 * 60:
        raise ToolError("Those dates are too far apart.")
    off = _holidays(o.country, set(range(a.year, b.year + 1)))
    days = (b - a).days
    working = sum(1 for n in range(1, days + 1) if _works(a + dt.timedelta(days=n), off))
    passed = [f"{d.isoformat()} {name}" for d, name in sorted(off.items()) if a < d <= b and d.weekday() < 5]
    data = {"days": days, "weeks": round(days / 7, 1), "working_days": working, "public_holidays_on_weekdays": passed}
    return Out(note=f"{plural(days, 'day')}, of which {plural(working, 'working day')}.", data=data)


class AddIn(Options):
    start: dt.date = opt(..., "From")
    days: int = opt(..., "Days to add", "A minus number counts back.", ge=-36500, le=36500)
    only_working_days: bool = opt(False, "Count working days only")
    country: str = opt(
        "",
        "Country, for public holidays",
        "Two letters, such as IN, US, GB.",
        when={"only_working_days": True},
        max_length=2,
    )


@tool(
    "date.add",
    title="A date some days from now",
    blurb="The date 30 days, or 10 working days, after or before another: for due dates and notice periods.",
    engine=HOLIDAYS,
    options=AddIn,
    gives="text",
    keywords=("due date", "add days", "notice period", "deadline calculator", "business days from"),
)
def add(job: Job, o: AddIn) -> Out:
    if not o.only_working_days:
        day = o.start + dt.timedelta(days=o.days)
    else:
        step = 1 if o.days >= 0 else -1
        off = _holidays(
            o.country,
            {o.start.year + n for n in range(-1, abs(o.days) // 200 + 3)} | {o.start.year - abs(o.days) // 200 - 1},
        )
        day, left = o.start, abs(o.days)
        while left:
            day += dt.timedelta(days=step)
            if _works(day, off):
                left -= 1
    said = day.strftime("%A, %-d %B %Y")
    return Out(note=said, text=said, data={"date": day.isoformat()})


class ZonesIn(Options):
    when: dt.datetime = opt(..., "Date and time", "Like 2027-01-15 15:30.")
    here: str = opt(
        "Asia/Kolkata",
        "That time is in",
        "A place such as Asia/Kolkata, Europe/London, America/New_York.",
        max_length=60,
    )
    there: str = opt(
        "Europe/London, America/New_York", "Show it in", "One or more places, with commas between.", max_length=400
    )


@tool(
    "date.zones",
    title="A time in other time zones",
    blurb="What a meeting time is in other cities, with summer time taken care of.",
    engine=PYTHON,
    options=ZonesIn,
    gives="facts",
    keywords=("time zone converter", "world clock", "meeting planner", "ist to est", "utc"),
)
def zones(job: Job, o: ZonesIn) -> Out:
    def zone(name: str) -> ZoneInfo:
        try:
            return ZoneInfo(name.strip())
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ToolError(
                f"“{name.strip()}” isn't a place we know. Write it like Asia/Kolkata or Europe/London."
            ) from None

    moment = o.when.replace(tzinfo=zone(o.here)) if o.when.tzinfo is None else o.when
    rows = []
    for name in [n for n in o.there.split(",") if n.strip()][:12]:
        local = moment.astimezone(zone(name))
        rows.append(
            {
                "place": name.strip(),
                "time": local.strftime("%a %-d %b, %H:%M"),
                "from_utc": local.strftime("%z")[:3] + ":" + local.strftime("%z")[3:],
            }
        )
    if not rows:
        raise ToolError("Name at least one place to show the time in.")
    return Out(note="; ".join(f"{r['place']}: {r['time']}" for r in rows), data={"times": rows})
