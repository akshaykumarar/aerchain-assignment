---
name: packaging-normalization
description: Use for any unit, currency, weight, discount, freight or tax conversion of corrugated packaging quotes, and for comparison or award calculations.
---
# Normalize to: INR per piece, ex-tax, with freight basis shown
All pure functions with unit tests. Each returns value + formula + inputs used.
- Per 100 / per 1000: divide. "Per box/bundle/pack": needs pieces per pack; if unstated, ambiguous.
- Per kg: price x box weight. Use the RFx nominal weight if given. Otherwise estimate for an RSC box:
  blank length = 2(L+W) + joint allowance; blank width = W+H + trim; weight = area x
  (sum of liner GSM + flute GSM x take-up factor). Mark derived, show the assumptions and a
  sensitivity range.
- FX: one locked rate with date and source, editable by the buyer.
- Discounts: apply only when the condition is met by this award scenario; re-evaluate per scenario
  (a volume discount can vanish in a split award).
- Freight "extra" with no figure: landed cost unknown. Buyer may enter an assumption; label it.
- "Same as last year": resolve only against the loaded last-year price file, per line and vendor.
  Mark assumed. No matching history means missing.
- Tax inclusive quotes: back out the tax using the stated rate, else ambiguous.
