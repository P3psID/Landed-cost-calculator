"""Landed cost and margin of a product imported from China and sold on Amazon.fr.

All amounts are in euros unless the name says otherwise. The seller is a French
micro-entrepreneur under the VAT exemption (franchise en base): no VAT is charged
to customers, and the VAT paid on imports and on Amazon's fees is a final cost.
"""

import json
import math
import urllib.request
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

RATES = json.loads((Path(__file__).parent / "rates.json").read_text(encoding="utf-8"))
ECB_DAILY_RATES = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"


@dataclass(frozen=True)
class Scenario:
    # Product
    weight_g: float
    length_cm: float
    width_cm: float
    height_cm: float
    duty_rate: float
    usd_per_eur: float
    price: float  # paid by the customer, delivery included

    # Batch
    quantity: int
    unit_price_usd: float
    freight_to_eu: float  # freight and insurance up to the EU border
    delivery_in_eu: float  # from the EU border to the first warehouse
    clearance: float  # customs broker or courier fee, VAT included
    compliance: float  # lab tests, recycling schemes (REP)...

    # Sale
    channel: str  # "FBM": the seller ships, "FBA": Amazon ships
    professional_plan: bool
    monthly_sales: int
    ads_per_sale: float  # before VAT
    return_rate: float
    packaging: float
    postage: float  # FBM only


@dataclass(frozen=True)
class Result:
    costs: dict[str, float]  # per unit
    landed_cost: float  # per unit, once in the warehouse
    batch_cost: float  # cash needed before the first sale
    margin: float  # per unit
    roi: float
    break_even_units: int | None  # None if the batch never pays for itself


def read_dollar_rate(ecb_xml: bytes) -> tuple[float, date]:
    """Dollars for one euro, and the day of that rate, from the ECB's daily reference rates file."""
    day = ElementTree.fromstring(ecb_xml).find(".//{*}Cube[@time]")
    dollar = day.find("{*}Cube[@currency='USD']")
    return float(dollar.get("rate")), date.fromisoformat(day.get("time"))


def latest_dollar_rate() -> tuple[float, date]:
    """The European Central Bank's latest rate. Raises OSError if it cannot be downloaded."""
    with urllib.request.urlopen(ECB_DAILY_RATES, timeout=10) as response:
        return read_dollar_rate(response.read())


def import_costs(s: Scenario, rates=RATES) -> dict[str, float]:
    """Cost of bringing the whole batch to the first warehouse in France."""
    goods = s.quantity * s.unit_price_usd / s.usd_per_eur
    duty = s.duty_rate * (goods + s.freight_to_eu)
    vat = rates["vat"] * (goods + s.freight_to_eu + duty + s.delivery_in_eu)
    return {
        "Product": goods,
        "Freight": s.freight_to_eu + s.delivery_in_eu,
        "Customs duty": duty,
        "Import VAT": vat,
        "Customs clearance": s.clearance,
        "Compliance": s.compliance,
    }


def fba_fee(s: Scenario, rates=RATES) -> float:
    """Amazon's fulfilment fee for one unit, before VAT and fuel surcharge."""
    size = sorted((s.length_cm, s.width_cm, s.height_cm), reverse=True)
    fitting = [
        t for t in rates["fba_tiers"]
        if all(side <= limit for side, limit in zip(size, t["max_cm"]))
    ]

    # Low-price products are charged on their actual weight.
    if s.price <= rates["fba_low_price_limit"]:
        for tier in fitting:
            if "low_price" in tier and s.weight_g <= tier["max_g"]:
                return tier["low_price"]

    # Otherwise parcels are charged on actual or dimensional weight, whichever is higher.
    dimensional_g = math.prod(size) / 5000 * 1000
    for tier in fitting:
        is_parcel = "parcel" in tier["size"]
        weight = max(s.weight_g, dimensional_g) if is_parcel else s.weight_g
        if weight <= tier["max_g"]:
            return tier["standard"]

    raise ValueError("This product is larger or heavier than an FBA standard parcel (45 x 34 x 26 cm, 11.9 kg).")


def selling_costs(s: Scenario, rates=RATES) -> dict[str, float]:
    """Cost of selling one unit on Amazon.fr."""
    with_vat = 1 + rates["vat"]

    commission = max(rates["commission"] * s.price, rates["commission_minimum"]) * with_vat
    if s.professional_plan:
        plan = rates["professional_plan_per_month"] / s.monthly_sales * with_vat
    else:
        plan = rates["individual_plan_per_sale"] * with_vat

    if s.channel == "FBA":
        delivery = fba_fee(s, rates) * (1 + rates["fba_fuel_surcharge"]) * with_vat
        volume_m3 = s.length_cm * s.width_cm * s.height_cm / 1_000_000
        monthly_rate = (9 * rates["storage_per_m3_jan_sep"] + 3 * rates["storage_per_m3_oct_dec"]) / 12
        average_months = s.quantity / s.monthly_sales / 2
        storage = volume_m3 * monthly_rate * average_months * with_vat
    else:
        delivery = s.postage
        storage = 0

    contributions = rates["social_contributions"] * s.price

    # A returned unit is refunded and not resold. Commission and contributions are not due on it.
    returns = s.return_rate * (s.price - commission - contributions)

    return {
        "Amazon commission": commission,
        "Amazon plan": plan,
        "Advertising": s.ads_per_sale * with_vat,
        "Delivery to customer": delivery,
        "Packaging": s.packaging,
        "Storage": storage,
        "Social contributions": contributions,
        "Returns": returns,
    }


def evaluate(s: Scenario, rates=RATES) -> Result:
    batch = import_costs(s, rates)
    selling = selling_costs(s, rates)
    batch_cost = sum(batch.values())
    earned_per_sale = s.price - sum(selling.values())
    margin = earned_per_sale - batch_cost / s.quantity

    break_even = math.ceil(batch_cost / earned_per_sale) if earned_per_sale > 0 else None
    if break_even is not None and break_even > s.quantity:
        break_even = None

    return Result(
        costs={name: cost / s.quantity for name, cost in batch.items()} | selling,
        landed_cost=batch_cost / s.quantity,
        batch_cost=batch_cost,
        margin=margin,
        roi=margin * s.quantity / batch_cost,
        break_even_units=break_even,
    )


def minimum_price(s: Scenario, rates=RATES) -> float | None:
    """Lowest selling price without a loss, to the next 10 cents (None above 200 euros)."""
    for tenths in range(1, 2001):
        price = tenths / 10
        if evaluate(replace(s, price=price), rates).margin >= 0:
            return price
    return None


def what_if(s: Scenario, rates=RATES) -> dict[str, float]:
    """Margin per unit when one assumption changes."""
    cases = {
        "Current assumptions": s,
        "Freight doubles": replace(s, freight_to_eu=2 * s.freight_to_eu),
        "Selling price drops by 10%": replace(s, price=0.9 * s.price),
        "10% of orders are returned": replace(s, return_rate=0.10),
        "Customs duty rises by 10 points": replace(s, duty_rate=s.duty_rate + 0.10),
    }
    return {name: evaluate(case, rates).margin for name, case in cases.items()}
