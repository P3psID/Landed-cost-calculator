"""Every expected value below was worked out by hand from the published rates."""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from engine import (Scenario, evaluate, fba_fee, import_costs, minimum_price, read_dollar_rate,
                    selling_costs, what_if)

EXAMPLE = json.loads((Path(__file__).parent / "example.json").read_text(encoding="utf-8"))
RATE = 1.0827  # dollars for one euro, ECB rate of 3 December 2026
TEST = Scenario(**EXAMPLE["product"], **EXAMPLE["test"], usd_per_eur=RATE)
SCALE = Scenario(**EXAMPLE["product"], **EXAMPLE["scale"], usd_per_eur=RATE)

ECB_FILE = b"""<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
  <gesmes:subject>Reference rates</gesmes:subject>
  <Cube>
    <Cube time='2026-12-04'>
      <Cube currency='USD' rate='1.0801'/>
      <Cube currency='JPY' rate='173.95'/>
    </Cube>
  </Cube>
</gesmes:Envelope>"""

# 100 units bought 2.50 EUR each, sold 15 EUR, no returns and no compliance cost.
SIMPLE = replace(TEST, usd_per_eur=1, unit_price_usd=2.50, compliance=0, return_rate=0)


def test_read_dollar_rate():
    assert read_dollar_rate(ECB_FILE) == (1.0801, date(2026, 12, 4))


def test_supplier_price_is_converted_to_euros():
    assert import_costs(TEST)["Product"] == pytest.approx(100 * 2.70 / RATE)


def test_import_costs():
    costs = import_costs(SIMPLE)
    assert costs["Customs duty"] == pytest.approx(10.80)  # 2.7% x (250 + 150)
    assert costs["Import VAT"] == pytest.approx(82.16)  # 20% x (250 + 150 + 10.80)
    assert sum(costs.values()) == pytest.approx(512.96)


def test_delivery_inside_the_eu_pays_vat_but_no_duty():
    costs = import_costs(replace(SIMPLE, delivery_in_eu=100))
    assert costs["Customs duty"] == pytest.approx(10.80)
    assert costs["Import VAT"] == pytest.approx(102.16)


def test_fbm_margin():
    # 15 - 5.1296 (landed) - 3.888 (Amazon) - 4.80 (postage, packaging) - 1.86 (contributions)
    assert evaluate(SIMPLE).margin == pytest.approx(-0.6776)


def test_fba_costs():
    costs = selling_costs(SCALE)
    assert costs["Delivery to customer"] == pytest.approx(3.96 * 1.02 * 1.2)
    assert costs["Amazon plan"] == pytest.approx(39 / 200 * 1.2)
    # 0.00072 m3 x 33.705 EUR per month x 2.5 months on average, plus VAT
    assert costs["Storage"] == pytest.approx(0.072803, abs=1e-6)


@pytest.mark.parametrize(
    "size, weight_g, price, fee",
    [
        ((15, 12, 2.5), 200, 15, 2.81),
        ((15, 12, 4), 200, 15, 3.96),
        ((4, 15, 12), 200, 20, 3.96),  # the order of the sides does not matter
        ((15, 12, 4), 200, 20.01, 4.39),  # above the low-price limit
        ((35, 25, 12), 300, 15, 4.71),  # low price: actual weight
        ((35, 25, 12), 300, 25, 7.80),  # standard: 2.1 kg dimensional weight
        ((45, 34, 26), 8000, 60, 8.84),
    ],
)
def test_fba_fee(size, weight_g, price, fee):
    length, width, height = size
    product = replace(SCALE, length_cm=length, width_cm=width, height_cm=height, weight_g=weight_g, price=price)
    assert fba_fee(product) == fee


def test_fba_fee_refuses_oversize():
    with pytest.raises(ValueError):
        fba_fee(replace(SCALE, length_cm=60))


def test_returned_unit_loses_price_but_not_fees():
    # 10% x (15 - 2.70 - 1.86)
    assert selling_costs(replace(SIMPLE, return_rate=0.10))["Returns"] == pytest.approx(1.044)


@pytest.mark.parametrize("scenario", [TEST, SCALE])
def test_costs_and_margin_add_up_to_the_price(scenario):
    result = evaluate(scenario)
    assert sum(result.costs.values()) + result.margin == pytest.approx(scenario.price)


def test_break_even():
    # Each sale brings 25 - 5.688 (Amazon) - 4.80 (postage, packaging) - 3.10 (contributions) = 11.412 EUR
    result = evaluate(replace(SIMPLE, price=25))
    assert result.break_even_units == 45  # 512.96 / 11.412 = 44.95
    assert evaluate(SIMPLE).break_even_units is None


@pytest.mark.parametrize("scenario", [TEST, SCALE])
def test_minimum_price_is_the_first_without_a_loss(scenario):
    price = minimum_price(scenario)
    assert evaluate(replace(scenario, price=price)).margin >= 0
    assert evaluate(replace(scenario, price=price - 0.10)).margin < 0


def test_what_if_only_makes_things_worse():
    margins = what_if(SCALE)
    base = margins.pop("Current assumptions")
    assert all(margin < base for margin in margins.values())
