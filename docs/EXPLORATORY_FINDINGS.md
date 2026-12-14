# Exploratory session: Sauce Labs My Demo App Android 2.2.0 (25)

- Run: `evidence/runs/20261213T130635805971Z-exploratory` (AI drove the emulator through Appium)
- Device: `emulator-5580`, AVD `mda_api33`, Android 13 (API 33), 1080x2340
- APK SHA-256: `318ef64bdcaff18e576d962ab1f557e0a2683b9b5210a6bb6b25cb0caeef62b4`
- Charter: when the buyer changes their mind, do product, quantity and amount stay correct from catalog to checkout?

Step numbers below match `NNN-*.png` / `NNN-*.xml` files and `steps.jsonl` in that run.
"Replayed" means a deterministic test checked it again without AI.

## Defects

The source (tag 2.2.0) marks F1-F3 as **intentionally introduced demo bugs**
(`ProductCatalogFragment.setAdapter`, `ProductDetailFragment.addToCart`). They are real behaviour of this build.

### F3 - Bolt T-Shirt: 1 selected, 10 added (money impact) - replayed
- Precondition: empty cart, price-ascending sort.
- Action: open Sauce Labs Bolt T-Shirt, leave quantity 1, Add to cart.
- Expected: 1 item, $ 15.99. Basis: the quantity shown on the detail screen and the catalog unit price.
- Observed: badge 10, line quantity 10, "10 Items", $ 159.90. Detail screen still shows 1.
- Evidence: steps 091-093.

### F1 - Opening the 7th listed product crashes the app - replayed
- Precondition: default name sort, cart holds Backpack x2.
- Action: tap the image of Sauce Labs Bike Light.
- Expected: product detail. Basis: every other opened tile shows its detail.
- Observed: app closes; `ArrayIndexOutOfBoundsException: length=6; index=6` (ProductCatalogFragment.java:156).
  After relaunch the cart is empty.
- Evidence: step 021 (the tap that hit the crash is recorded as 021-bike-detail; its locator then missed),
  `crash-01-bike-light.log`, steps 030-031.
- From source (not tried): every position after the 6th should behave the same.

### F2 - Opening the 2nd listed product crashes the app - replayed (name sort)
- Action: tap the 2nd tile: Backpack (green) by name, or Bike Light by price ascending.
- Observed: `NullPointerException ... Integer.intValue()` at the same line.
- Evidence: step 108 + `crash-02-bike-price-asc.log`; step 110 + `crash-03-green-backpack.log`.
- The price-ascending variant was observed once and is not part of the replay suite.

## Behaviour that held

| Observation | Steps | Replayed |
|---|---|---|
| Two products: 7.99x2 + 15.99 = $ 31.97, "3 Items" | 036-042 | yes |
| In-cart +/- updates line, count and total | 043-044 | yes |
| Adding the same product again merges into its line | 046-050 | yes |
| Remove Item removes only the chosen line | 051 | yes |
| Review total = subtotal + DHL $5.99; follows a late quantity change (37.97 -> 53.96) | 069-085 | yes |
| Order completes and empties the cart | 086-089 | yes |
| Detail quantity 0 disables Add to cart | 010 | no |
| Empty shipping form flags the required fields | 057 | no |
| Two colours of one product stay as two lines; minus at 1 removes only that line (colour checked by eye) | 098-102 | no |

## Minor observations (seen once, not replayed; no written requirement, so judgement calls)

- Country validation message is cut off: "Please provide your" (step 057).
- "1 Items" instead of "1 Item" (step 051).
- Remove Item took about 6 s against about 2 s for other taps (step 051; source shows a deliberate 5 s UI-thread block).
- Order review shows no per-line quantity, and shows the card number unmasked (steps 069-070).
- Shipping and payment forms are blank again when checking out a second time (step 074).

## Not tried / open

Descending sorts; most product variants; review-star dialog; locked-out and visual users; invalid card data;
billing address different from shipping; rotation; background/resume during checkout; menu screens
(WebView, QR, geolocation, biometrics, drawing); deep links; network faults; physical devices; other API levels.
