"""Streamlit interface. All the calculations are in engine.py."""

import io
import json
from pathlib import Path
from xml.etree import ElementTree

import altair as alt
import pandas as pd
import streamlit as st

from engine import RATES, Scenario, evaluate, latest_dollar_rate, minimum_price, what_if
from notes import load_notes, save_notes

NAMES = {"test": "Test batch", "scale": "Full batch"}

HOW = {
    "Product": "Supplier price, converted at the European Central Bank rate",
    "Freight": "From the supplier to the first warehouse in France",
    "Customs duty": "Duty rate × (product + freight to the EU border)",
    "Import VAT": f"{RATES['vat']:.0%} × (product + freight + duty). Not recoverable",
    "Customs clearance": "Courier or customs broker fee, VAT included",
    "Compliance": "Lab tests, recycling schemes (REP), safety instructions",
    "Amazon commission": f"{RATES['commission']:.0%} of the selling price, plus VAT",
    "Amazon plan": "€0.99 per sale, or €39 per month shared between the sales, plus VAT",
    "Advertising": "Ad spend per sale, plus VAT",
    "Delivery to customer": "FBM: postage. FBA: Amazon's fee for this size and weight, plus VAT",
    "Packaging": "Bag or box, label, instructions. FBM: also the shipping envelope",
    "Storage": "FBA only. Volume × average time in stock, plus VAT",
    "Social contributions": f"{RATES['social_contributions']:.1%} of the selling price",
    "Returns": "Refunded orders. The unit is not resold",
}

SIZE_HELP = "One unit in its sales packaging. Amazon's FBA fee depends on it: a thinner pack can fall into a cheaper band."

CHART_GROUPS = {
    "Product": ["Product"],
    "Import": ["Freight", "Customs duty", "Import VAT", "Customs clearance", "Compliance"],
    "Amazon fees and ads": ["Amazon commission", "Amazon plan", "Advertising"],
    "Delivery": ["Delivery to customer", "Packaging", "Storage"],
    "Social contributions": ["Social contributions"],
    "Returns": ["Returns"],
}
LIGHT = {"surface": "#ffffff", "text": "#31333f",
         "series": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]}
DARK = {"surface": "#171614", "text": "#fafafa",
        "series": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23"]}


def euros(amount: float) -> str:
    return f"{'−' if amount < 0 else ''}€{abs(amount):,.2f}"


def number(data, field, label, *, minimum=0.0, step=0.5, percent=False, decimals=2, help=None):
    """Number input that starts from the loaded value. Whole numbers stay whole."""
    factor = 100 if percent else 1
    value = data[field]
    if field in ("quantity", "monthly_sales"):
        return st.number_input(label, 1, None, int(value), step=10, key=f"{data['key']}-{field}", help=help)
    entered = st.number_input(
        label, minimum, None, round(float(value) * factor, 4), step=step,
        format=f"%.{decimals}f", key=f"{data['key']}-{field}", help=help,
    )
    return entered / factor


def product_inputs(data) -> dict:
    return {
        "price": number(data, "price", "Selling price (€)", minimum=0.5, help="What the customer pays, delivery included."),
        "weight_g": number(data, "weight_g", "Weight, packed (g)", minimum=1.0, step=10.0, decimals=0, help=SIZE_HELP),
        "length_cm": number(data, "length_cm", "Length, packed (cm)", minimum=0.1, decimals=1, help=SIZE_HELP),
        "width_cm": number(data, "width_cm", "Width, packed (cm)", minimum=0.1, decimals=1, help=SIZE_HELP),
        "height_cm": number(data, "height_cm", "Height, packed (cm)", minimum=0.1, decimals=1, help=SIZE_HELP),
        "duty_rate": number(data, "duty_rate", "Customs duty (%)", percent=True, help=(
            "Tax charged by EU customs on goods from outside the EU. It applies to the product plus the freight "
            "to the EU border, and is never refunded. The rate depends on the product's customs code: "
            "look it up in the EU's TARIC database.")),
    }


@st.cache_data(ttl="3h", show_spinner=False)
def cached_dollar_rate():
    return latest_dollar_rate()


def dollar_rate() -> float | None:
    """Today's European Central Bank rate, or one typed by hand if it cannot be downloaded."""
    try:
        rate, day = cached_dollar_rate()
    except (OSError, ElementTree.ParseError, AttributeError, TypeError, ValueError):
        st.warning("The European Central Bank rate could not be loaded. Type the rate of the day.")
        return st.number_input("US dollars for 1 euro", 0.01, None, None, step=0.01, format="%.4f", key="manual-rate")
    st.caption(f"Dollar prices are converted at €1 = ${rate:.4f}, the European Central Bank rate of {day.day} {day:%B %Y}.")
    return rate


def batch_inputs(data) -> dict:
    channel = st.radio("Who ships to the customer?", ["FBM", "FBA"], ["FBM", "FBA"].index(data["channel"]),
                       key=f"{data['key']}-channel", horizontal=True, help="FBM: you. FBA: Amazon, from its French warehouses.")
    plan = st.radio("Amazon plan", ["Individual", "Professional"], int(data["professional_plan"]),
                    key=f"{data['key']}-plan", horizontal=True,
                    help="Individual: €0.99 per sale. Professional: €39 per month, cheaper above about 40 sales a month. Both before VAT.")
    return {
        "channel": channel,
        "professional_plan": plan == "Professional",
        "quantity": number(data, "quantity", "Units in the batch", help="Units ordered from the supplier."),
        "unit_price_usd": number(data, "unit_price_usd", "Supplier price per unit ($)", step=0.1, help="Price per unit quoted by the supplier."),
        "freight_to_eu": number(data, "freight_to_eu", "Freight to the EU border (€)", step=10.0, help=(
            "Transport and insurance from the supplier to the EU. Customs duty is charged on this amount too. "
            "With an express courier, enter the whole price here.")),
        "delivery_in_eu": number(data, "delivery_in_eu", "Delivery from the border to the warehouse (€)", step=10.0, help=(
            "Transport from the port or airport to your home or to Amazon's warehouse. "
            "Enter 0 if the freight price already covers it.")),
        "clearance": number(data, "clearance", "Customs clearance, VAT included (€)", step=10.0, help=(
            "Fee from the courier or customs broker who files the customs declaration for you. It sometimes includes "
            "a fee for paying the duty and VAT on your behalf. It carries 20% VAT that you cannot recover.")),
        "compliance": number(data, "compliance", "Compliance costs (€)", step=10.0, help=(
            "What it costs to be allowed to sell the product in France: lab tests, registration with the recycling "
            "schemes (REP) for the product and its packaging, safety instructions in French. "
            "Amazon asks for the REP registration number before you can sell.")),
        "monthly_sales": number(data, "monthly_sales", "Sales per month", help=(
            "Used to share the Professional plan between sales, and to estimate how long stock stays in Amazon's warehouse.")),
        "ads_per_sale": number(data, "ads_per_sale", "Advertising per sale, before VAT (€)", step=0.1, help="Average Amazon advertising cost per sale."),
        "return_rate": number(data, "return_rate", "Returned orders (%)", percent=True, step=1.0, help=(
            "Share of orders refunded. A returned unit is counted as lost.")),
        "packaging": number(data, "packaging", "Packaging per unit (€)", step=0.1, help=(
            "Bag or box, label and French instructions. In FBM, add the shipping envelope. In FBA, Amazon packs "
            "the parcel, but each unit must arrive in its own packaging with an Amazon barcode label, or Amazon "
            "charges to add them. Enter 0 if the supplier does it.")),
        "postage": number(data, "postage", "Postage per order (€)", step=0.1, help=(
            "What La Poste, Mondial Relay or Colissimo charges to send one order to the customer.")) if channel == "FBM" else data["postage"],
    }


def load_inputs():
    """Example figures, or the user's own quotes if a file was uploaded."""
    uploaded = st.file_uploader("Open saved quotes", type="json", help="A file saved earlier with the button below.")
    if uploaded is None:
        return json.loads((Path(__file__).parent / "example.json").read_text(encoding="utf-8")), "example"
    try:
        data = json.load(uploaded)
        data["product"].pop("usd_per_eur", None)  # saved by an earlier version
        for name in NAMES:
            Scenario(**data["product"], **data[name], usd_per_eur=1)
        return data, uploaded.file_id
    except (ValueError, KeyError, TypeError):
        st.error("This file was not saved by this calculator.")
        st.stop()


def save_typed_notes() -> None:
    try:
        st.session_state.notes_saved_at = save_notes(st.session_state.notes)
    except OSError:
        st.session_state.notes_saved_at = "failed"


def notes_popover() -> None:
    """A private notepad, saved on the computer running the app."""
    # On a hosted copy, visitors would share one file: offer the notes only on the user's own computer.
    if st.context.ip_address is not None:
        return
    with st.popover("Notes", icon=":material/sticky_note_2:"):
        if "notes" not in st.session_state:
            try:
                st.session_state.notes, st.session_state.notes_saved_at = load_notes()
            except ValueError:
                st.error("The file private/notes.json is damaged. Fix or delete it to use the notes.")
                return
        st.text_area("Notes", key="notes", height=320, label_visibility="collapsed",
                     placeholder="Ideas, suppliers to contact, questions...", on_change=save_typed_notes)
        saved_at = st.session_state.notes_saved_at
        if saved_at == "failed":
            st.error("The notes could not be saved.")
        else:
            when = f" Last saved {saved_at[:10]} at {saved_at[11:16]}." if saved_at else ""
            st.caption(f"Saved when you click outside the box, in private/notes.json on this computer only.{when}")


def show_summary(name: str, scenario: Scenario, result) -> None:
    shipped_by = "shipped by Amazon" if scenario.channel == "FBA" else "shipped by you"
    st.subheader(NAMES[name])
    st.caption(f"{scenario.quantity:,} units, {shipped_by} ({scenario.channel})")

    if result.margin >= 0:
        st.success(f"Earns {euros(result.margin)} per unit", icon=":material/check_circle:")
    else:
        st.error(f"Loses {euros(-result.margin)} per unit", icon=":material/cancel:")

    lowest = minimum_price(scenario)
    left, right = st.columns(2)
    left.metric("Cost per unit in France", euros(result.landed_cost))
    right.metric("Lowest price without a loss", euros(lowest) if lowest else "Over €200")
    left.metric("Cash needed for the batch", euros(result.batch_cost))
    right.metric("Return on that cash", f"{result.roi:.0%}".replace("-", "−"))
    if result.break_even_units:
        st.write(f"The batch is paid back after **{result.break_even_units:,} sales**.")
    else:
        st.write("The batch is not paid back, even if every unit is sold.")

    if scenario.channel == "FBA" and scenario.quantity / scenario.monthly_sales > 8:
        st.warning("This batch takes more than 8 months to sell. Amazon then adds an aged-stock fee, not counted here.")


def cost_chart(results: dict, price: float) -> alt.LayerChart:
    colors = DARK if st.context.theme.type == "dark" else LIGHT
    rows = [
        {"batch": NAMES[name], "part": part, "order": order,
         "cost": sum(result.costs[line] for line in lines)}
        for name, result in results.items()
        for order, (part, lines) in enumerate(CHART_GROUPS.items())
    ]
    totals = [{"batch": NAMES[name], "total": sum(r.costs.values()), "label": euros(sum(r.costs.values()))}
              for name, r in results.items()]
    batches = alt.Y("batch:N", sort=list(NAMES.values()), title=None, axis=alt.Axis(ticks=False, domain=False))
    longest = max([price] + [row["total"] for row in totals])
    room_for_labels = alt.Scale(domain=[0, longest * 1.25], nice=False)

    bars = alt.Chart(pd.DataFrame(rows)).mark_bar(size=24, stroke=colors["surface"], strokeWidth=2).encode(
        x=alt.X("cost:Q", stack="zero", title="Cost per unit (€)", scale=room_for_labels),
        y=batches,
        color=alt.Color("part:N", sort=list(CHART_GROUPS), title=None,
                        scale=alt.Scale(domain=list(CHART_GROUPS), range=colors["series"]),
                        legend=alt.Legend(orient="top", columns=2, labelLimit=0)),
        order="order:Q",
        tooltip=[alt.Tooltip("batch:N", title="Batch"), alt.Tooltip("part:N", title="Cost"),
                 alt.Tooltip("cost:Q", title="Per unit (€)", format=".2f")],
    )
    total_labels = alt.Chart(pd.DataFrame(totals)).mark_text(align="left", dx=8, color=colors["text"], fontSize=13).encode(
        x="total:Q", y=batches, text="label:N")
    price_data = pd.DataFrame([{"price": price, "label": f"Selling price {euros(price)}"}])
    price_line = alt.Chart(price_data).mark_rule(color=colors["text"], strokeWidth=2).encode(x="price:Q")
    price_label = alt.Chart(price_data).mark_text(align="right", dx=-6, color=colors["text"], fontSize=13).encode(
        x="price:Q", y=alt.value(8), text="label:N")
    return (bars + price_line + total_labels + price_label).properties(height=300)


def cost_table(results: dict, price: float) -> pd.DataFrame:
    table = pd.DataFrame({NAMES[name]: result.costs for name, result in results.items()})
    table.loc["Total cost"] = table.sum()
    table.loc["Selling price"] = price
    table.loc["Margin"] = table.loc["Selling price"] - table.loc["Total cost"]
    table["How it is calculated"] = [HOW.get(line, "") for line in table.index]
    return table.rename_axis("Per unit").reset_index()


def to_excel(table: pd.DataFrame) -> bytes:
    file = io.BytesIO()
    with pd.ExcelWriter(file, engine="openpyxl") as writer:
        table.round(2).to_excel(writer, sheet_name="Cost per unit", index=False)
        sheet = writer.sheets["Cost per unit"]
        for column, width in zip("ABCD", (24, 14, 14, 70)):
            sheet.column_dimensions[column].width = width
        for row in sheet.iter_rows(min_row=2, min_col=2, max_col=3):
            for cell in row:
                cell.number_format = '#,##0.00 "€"'
    return file.getvalue()


st.set_page_config(page_title="Landed Cost Calculator", page_icon=":material/local_shipping:", layout="wide")

with st.sidebar:
    data, source = load_inputs()
    for section in data:
        data[section]["key"] = f"{source}-{section}"
    product_tab, test_tab, scale_tab = st.tabs(["Product", "Test batch", "Full batch"])
    with product_tab:
        product = product_inputs(data["product"])
        usd_per_eur = dollar_rate()
    with test_tab:
        test = batch_inputs(data["test"])
    with scale_tab:
        scale = batch_inputs(data["scale"])
    st.download_button("Save these quotes", json.dumps({"product": product, "test": test, "scale": scale}, indent=2),
                       "quotes.json", "application/json", on_click="ignore", width="stretch")

with st.container(horizontal=True, horizontal_alignment="right"):
    notes_popover()

st.title("Landed Cost Calculator")
st.write("What a product bought in China really costs once it is sold on Amazon.fr. "
         "I don't charge VAT thanks to the French micro-entrepreneur status.")
if source == "example":
    st.info("Example: resistance bands. The supplier, freight and postage prices are made up. Replace them with your own quotes in the side panel.")

if usd_per_eur is None:
    st.info("Type the dollar exchange rate in the side panel to see the results.")
    st.stop()

scenarios = {name: Scenario(**product, **batch, usd_per_eur=usd_per_eur) for name, batch in (("test", test), ("scale", scale))}
try:
    results = {name: evaluate(scenario) for name, scenario in scenarios.items()}
except ValueError as error:
    st.error(str(error))
    st.stop()

for column, name in zip(st.columns(2, gap="large"), scenarios):
    with column:
        show_summary(name, scenarios[name], results[name])

st.subheader("Where the money goes")
st.altair_chart(cost_chart(results, product["price"]), width="stretch")

money = {name: st.column_config.NumberColumn(format="euro") for name in NAMES.values()}
table = cost_table(results, product["price"])
st.dataframe(table, hide_index=True, column_config=money, height="content")
st.download_button("Download as Excel", to_excel(table), "cost_per_unit.xlsx", on_click="ignore")

st.subheader("What if something changes?")
changes = pd.DataFrame({NAMES[name]: what_if(scenario) for name, scenario in scenarios.items()})
st.dataframe(changes.rename_axis("Margin per unit if...").reset_index(), hide_index=True, column_config=money)

st.caption(f"Margins are before income tax. Rates checked on {RATES['checked_on']}. Sources: "
           + ", ".join(f"[{name}]({url})" for name, url in RATES["sources"].items()) + ".")
