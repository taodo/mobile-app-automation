"""Regression tests exported from exploratory run 20261213T130635805971Z-exploratory.

Expected amounts = unit price read from the CATALOG x quantity the test itself chose.
The cart/review totals under test are never used to build expectations.
"""
from decimal import Decimal

import pytest

EXPLORATORY = '20261213T130635805971Z-exploratory'
ONESIE = 'Sauce Labs Onesie'
TSHIRT = 'Test.allTheThings() T-Shirt'
BOLT = 'Sauce Labs Bolt T-Shirt'
DHL_STANDARD = Decimal('5.99')  # delivery fee shown on the review screen, exploratory step 070


@pytest.mark.case('SAUCE-001')
@pytest.mark.origin(run=EXPLORATORY, steps='035-051', finding='cart keeps the right lines and totals')
def test_cart_edits_keep_right_items_quantities_and_total(app):
    app.sort_price_ascending()
    onesie = app.catalog_price(ONESIE)
    tshirt = app.catalog_price(TSHIRT)

    app.add_to_cart(ONESIE, 2, onesie, badge_after=2)
    app.back_to_catalog()
    app.add_to_cart(TSHIRT, 1, tshirt, badge_after=3)
    app.open_cart()
    app.check_cart({ONESIE: (onesie, 2), TSHIRT: (tshirt, 1)})

    app.cart_line_tap(ONESIE, 'plusIV')
    app.check_cart({ONESIE: (onesie, 3), TSHIRT: (tshirt, 1)})
    app.cart_line_tap(ONESIE, 'minusIV')
    app.check_cart({ONESIE: (onesie, 2), TSHIRT: (tshirt, 1)})

    app.driver.back()  # cart -> T-shirt detail
    app.check('back shows product', lambda: app.text('productTV'), TSHIRT)
    app.back_to_catalog()
    app.add_to_cart(ONESIE, 1, onesie, badge_after=4)  # same product again must merge, not duplicate
    app.open_cart()
    app.check_cart({ONESIE: (onesie, 3), TSHIRT: (tshirt, 1)})

    app.cart_line_tap(ONESIE, 'removeBt')
    app.check_cart({TSHIRT: (tshirt, 1)})


@pytest.mark.case('SAUCE-002')
@pytest.mark.origin(run=EXPLORATORY, steps='053-089', finding='review follows a late quantity change')
def test_checkout_review_follows_changed_quantity_and_order_empties_cart(app):
    app.sort_price_ascending()
    price = app.catalog_price(TSHIRT)
    app.add_to_cart(TSHIRT, 2, price, badge_after=2)
    app.open_cart()
    app.check_cart({TSHIRT: (price, 2)})
    app.tap('cartBt')
    app.login_demo_user()
    app.fill_shipping_and_payment()

    def check_review(quantity):
        app.check('review item count', lambda: app.text('itemNumberTV'), f'{quantity} Items')
        app.check('review total incl. delivery', lambda: Decimal(app.text('totalAmountTV').strip('$ ')),
                  price * quantity + DHL_STANDARD)
        app.check('review product', lambda: app.text('titleTV'), TSHIRT)

    check_review(2)
    app.tap('cartRL')  # buyer changes their mind at the last step
    app.cart_line_tap(TSHIRT, 'plusIV')
    app.check_cart({TSHIRT: (price, 3)})
    app.tap('cartBt')
    app.fill_shipping_and_payment()
    check_review(3)

    app.scroll_into_view('new UiSelector().resourceIdMatches(".*:id/amountTV")')
    app.check('delivery fee', lambda: app.text('amountTV'), f'${DHL_STANDARD}')
    app.tap('paymentBtn')
    app.check('order confirmation', lambda: app.text('completeTV'), 'Checkout Complete')
    app.tap('shoopingBt')  # sic: the app's own resource id
    app.on_catalog()
    app.tap('cartRL')
    app.check('cart empty after order', lambda: app.text('noItemTitleTV'), 'No Items')


@pytest.mark.case('SAUCE-003')
@pytest.mark.origin(run=EXPLORATORY, steps='091-093', finding='F3: 1 Bolt T-Shirt selected, 10 added')
def test_bolt_tshirt_cart_quantity_matches_selection(app):
    app.sort_price_ascending()
    price = app.catalog_price(BOLT)
    app.open_product(BOLT)
    app.check('selected quantity', lambda: app.text('noTV'), '1')
    app.tap('cartBt')
    app.open_cart()
    app.check('cart quantity', lambda: app.text('noTV'), '1')
    app.check_cart({BOLT: (price, 1)})


@pytest.mark.parametrize('product', [
    pytest.param('Sauce Labs Backpack (green)', id='2nd-position', marks=pytest.mark.case('SAUCE-004')),
    pytest.param('Sauce Labs Bike Light', id='7th-position', marks=pytest.mark.case('SAUCE-005')),
])
@pytest.mark.origin(run=EXPLORATORY, steps='021 (crash-01), 108, 110', finding='F1/F2: opening a listed product crashes')
def test_listed_product_opens_without_crash(app, product):
    price = app.catalog_price(product)
    app.open_product(product, 'product detail opened')
    app.check('detail unit price', lambda: Decimal(app.text('priceTV').strip('$ ')), price)
