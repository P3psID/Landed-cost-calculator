# Landed Cost Calculator

A product costs $2.70 from a supplier in China. How much is left after it is imported into France and sold on Amazon.fr?

I built this tool to answer that question before buying stock for my own e-commerce test. It compares a small test batch that I ship myself (FBM) with a full batch shipped by Amazon (FBA).

![The calculator comparing a test batch and a full batch](docs/screenshot.jpg)

## Case study: resistance bands sold at €15

The customs, tax and Amazon rates are real. The supplier, freight and postage prices are examples. Dollar prices are converted at €1 = $1.0865, the European Central Bank rate of 7 December 2026.

| | Test batch | Full batch | Full batch, flatter pack |
|---|---|---|---|
| Units | 100 | 1,000 | 1,000 |
| Shipped to the customer by | Me | Amazon | Amazon |
| Pack thickness | 4 cm | 4 cm | **2.5 cm** |
| Supplier price | €2.49 | €1.84 | €1.84 |
| Cost once in France | €6.61 | €3.27 | €3.27 |
| **Margin per unit** | **−€2.68** | **−€0.51** | **+€0.93** |

What this shows:

- **The supplier price is a small part of the cost.** In the test batch, a €2.49 product costs €6.61 once it reaches France.
- **A test batch says little about profitability.** Fixed costs are spread over 100 units instead of 1,000. The test is there to measure demand.
- **Packaging decides the result.** Amazon charges €2.81 to ship a pack up to 2.5 cm thick, and €3.96 up to 4 cm. With VAT and the fuel surcharge, the thinner pack saves €1.41 per sale, which turns the loss into a profit.

## What is included

| Step | Costs |
|---|---|
| Import | Product, freight, customs duty, import VAT, clearance, compliance |
| Sale | Amazon commission and plan, advertising, delivery, packaging, storage, returns |
| Tax | Social contributions, charged on sales rather than on profit |

Supplier prices are entered in dollars. The tool converts them at the European Central Bank's latest rate, downloaded when it starts and refreshed every three hours.

The seller is a French micro-entrepreneur who does not charge VAT. The VAT paid on imports and on Amazon's fees cannot be recovered, so it counts as a cost.

The tool also gives the lowest selling price without a loss and the number of sales needed to pay back the batch. It then shows the effect of higher freight, a lower price, more returns or a higher duty.

## Limits

- Margins are before income tax.
- The dollar conversion ignores bank and payment fees.
- Stock is kept in France. Storing it in another EU country creates VAT obligations there.
- With an express courier, duty is calculated on the whole freight price, which slightly overstates it.
- A returned unit is never resold, and Amazon is assumed to refund its full commission.
- The customs code used for resistance bands (9506 91 90, 2.7% duty) has not been confirmed by a binding ruling.
- Rates were checked on 4 December 2026. They are all in `rates.json`, with their sources.

**Next step:** compare these estimates with the invoices from my first real import.

## Run it

```
pip install -r requirements.txt
streamlit run app.py
```

Run the tests with `python -m pytest`.

The **Notes** button at the top right opens a private notepad. It is saved in `private/notes.json`, which git ignores, so each copy of the project keeps its own notes. It only appears when the app is opened on the computer that runs it.

| File | Role |
|---|---|
| `engine.py` | All the calculations |
| `rates.json` | Tax, customs and Amazon rates |
| `example.json` | The example above |
| `app.py` | The interface |
| `notes.py` | Saving the private notes |
| `test_engine.py`, `test_notes.py` | Checks against results worked out by hand, and of the notes file |
