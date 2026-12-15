"""Optional persona cases (M4). Expected amounts come from catalog prices and quantities chosen here."""
import xml.etree.ElementTree as ET
from decimal import Decimal

import pytest

from apps.saucelabs.pages import PACKAGE, money
from mda.personas import control_label, interrupt, screen_size, ui_integrity_issues

ONESIE = 'Sauce Labs Onesie'
DHL_STANDARD = Decimal('5.99')  # delivery fee, as in the purchase suite
# Starred shipping fields: (value, error element, error text) as the app shows them.
REQUIRED = {
    'fullNameET': ('Demo Buyer', 'fullNameErrorTV', 'Please provide your full name.'),
    'address1ET': ('1 Test Street', 'address1ErrorTV', 'Please provide your address.'),
    'cityET': ('Testville', 'cityErrorTV', 'Please provide your city.'),
    'zipET': ('10000', 'zipErrorTV', 'Please provide your zip'),
    'countryET': ('Vietnam', 'countryErrorTV', 'Please provide your'),
}


def inspect(app, name, keys, labelled):
    """Assert the integrity of the current screen; note which of its key controls carry a label."""
    size = screen_size(app.driver.get_screenshot_as_png())
    app.check(f'{name}: UI integrity', lambda: ui_integrity_issues(app.driver.page_source, *size), [])
    xml = app.driver.page_source
    found = {key: bool(control_label(xml, key)) for key in keys}
    app.record(f'{name}: key control labels', actual=found)
    labelled.update({f'{name}/{key}': value for key, value in found.items()})


@pytest.mark.case('SAUCE-P01')
@pytest.mark.persona('perfectionist')
def test_purchase_flow_screens_are_intact_and_labelled(app):
    labelled = {}
    inspect(app, 'catalog', ['menuIV', 'sortIV', 'cartRL'], labelled)
    app.sort_price_ascending()
    price = app.catalog_price(ONESIE)
    app.open_product(ONESIE)
    inspect(app, 'detail', ['minusIV', 'plusIV', 'cartBt', 'cartRL'], labelled)
    app.tap('cartBt')
    app.open_cart()
    app.check_cart({ONESIE: (price, 1)})
    inspect(app, 'cart', ['minusIV', 'plusIV', 'removeBt', 'cartBt'], labelled)
    app.tap('cartBt')
    app.find(app.rid('username1TV'))
    inspect(app, 'login', ['username1TV', 'loginBtn'], labelled)
    app.login_demo_user()
    app.check('shipping step', lambda: app.text('enterShippingAddressTV'), 'Enter a shipping address')
    inspect(app, 'shipping', [*REQUIRED, 'paymentBtn'], labelled)
    app.fill_shipping_and_payment()
    inspect(app, 'review', ['paymentBtn', 'cartRL'], labelled)
    app.check('every key control has a visible or spoken label', lambda: labelled, dict.fromkeys(labelled, True))


def merge_viewport(seen, page):
    """Append a viewport's (title, price) tiles to those already seen, overlapping them by position."""
    if not seen:
        return list(page)
    for size in range(min(len(seen), len(page)), 0, -1):
        pairs = list(zip(seen[-size:], page[:size]))
        if all(old[0] == new[0] and (None in (old[1], new[1]) or old[1] == new[1]) for old, new in pairs):
            return seen[:-size] + [(new[0], old[1] if new[1] is None else new[1]) for old, new in pairs] + page[size:]
    raise RuntimeError('Two catalog viewports do not overlap: tiles may have been missed')


# The whole catalog is longer than the 10 gestures App._scroll_top allows.
MAX_SCROLLS = 80


def to_top(app):
    for _ in range(MAX_SCROLLS):
        if not app._scroll('up'):
            return
    raise RuntimeError('The catalog never scrolled back to the top')


def small_scroll_down(app):
    """The adapter's gesture at half its distance, so consecutive viewports always share a whole title row
    (a 60% step can leave none). True while the list can still scroll."""
    area = app.find(app.rid('scrollView'))
    return app.driver.execute_script('mobile: scrollGesture',
                                     {'elementId': area.id, 'direction': 'down', 'percent': 0.3})


def catalog_tiles(app):
    """(title, price) of every tile occurrence in catalog order, after proving the scan reached the end."""
    to_top(app)
    tiles, more, reached_end = [], True, False
    for _ in range(MAX_SCROLLS):
        page = []
        for grid in ET.fromstring(app.driver.page_source).iter():
            if grid.get('resource-id') != f'{PACKAGE}:id/productRV':
                continue
            for tile in grid:
                got = {node.get('resource-id', '').split('/')[-1]: node.get('text') for node in tile.iter()}
                if got.get('titleTV'):  # a clipped price is filled in by the viewport that shows it
                    page.append((got['titleTV'], money(got['priceTV']) if got.get('priceTV') else None))
        tiles = merge_viewport(tiles, page)
        if not more:
            reached_end = True
            break
        more = small_scroll_down(app)
    if not reached_end:
        raise RuntimeError('The catalog scan never reached the end of the list')
    app.check('every scanned product shows a price',
              lambda: [title for title, price in tiles if price is None], [])
    return tiles


@pytest.mark.case('SAUCE-P02')
@pytest.mark.persona('diligent')
def test_price_sort_orders_the_whole_catalog_and_keeps_every_price(app):
    before = catalog_tiles(app)
    app.check('catalog read before sorting',
              lambda: len(before) > 1 and ONESIE in [title for title, _ in before], True)
    to_top(app)  # sorting keeps the list's offset, and the sort check reads the first visible tile
    app.sort_price_ascending()
    after = catalog_tiles(app)
    app.record('read_sorted_prices', actual=[(title, str(price)) for title, price in after])
    app.check('same products and prices after sorting', lambda: sorted(after), sorted(before))
    listed = [price for _, price in after]
    app.check('prices never decrease down the sorted catalog',
              lambda: [(str(a), str(b)) for a, b in zip(listed, listed[1:]) if a > b], [])


@pytest.mark.case('SAUCE-P03')
@pytest.mark.persona('diligent')
def test_checkout_requires_every_starred_shipping_field(app):
    app.sort_price_ascending()
    price = app.catalog_price(ONESIE)
    app.add_to_cart(ONESIE, 1, price, badge_after=1)
    app.open_cart()
    app.tap('cartBt')
    app.login_demo_user()
    app.check('shipping step', lambda: app.text('enterShippingAddressTV'), 'Enter a shipping address')

    def hide_keyboard():
        if app.driver.is_keyboard_shown():
            app.driver.hide_keyboard()

    def fill(name, value):
        app.type(name, value)
        hide_keyboard()

    for name, (value, _, _) in REQUIRED.items():
        fill(name, value)
    # State/Region and Address Line 2 carry no star and stay empty throughout.
    for name, (value, error, message) in REQUIRED.items():
        app.find(app.rid(name)).clear()
        app.record('clear', locator=name)
        hide_keyboard()
        app.tap('paymentBtn')

        def outcome():
            shown = app.driver.find_elements(*app.rid(error))
            return {'payment screen': bool(app.driver.find_elements(*app.rid('enterPaymentMethodTV'))),
                    # prefix only: the app's own country message stops after "your"
                    'error': shown[0].text[:len(message)] if shown else None}

        app.check(f'{name} missing: blocked with its error', outcome, {'payment screen': False, 'error': message})
        fill(name, value)
    app.tap('paymentBtn')
    app.check('all starred fields reach payment', lambda: app.text('enterPaymentMethodTV'), 'Enter a payment method')


@pytest.mark.case('SAUCE-P04')
@pytest.mark.persona('chaotic')
def test_interrupted_checkout_keeps_the_cart_and_orders_once(app):
    app.sort_price_ascending()
    price = app.catalog_price(ONESIE)
    app.add_to_cart(ONESIE, 2, price, badge_after=2)
    app.open_cart()
    cart = {ONESIE: (price, 2)}
    app.check_cart(cart)

    def background(where):
        interrupt(app.driver, PACKAGE, 'background')
        app.record(f'resumed from background on {where}', shot=True)

    background('cart')
    app.check('cart screen after resume', lambda: app.text('productTV'), 'My Cart')
    app.check_cart(cart)
    app.driver.back()
    app.record('back')
    app.check('back shows product', lambda: app.text('productTV'), ONESIE)
    app.open_cart()
    app.check_cart(cart)

    app.tap('cartBt')
    app.login_demo_user()
    app.fill_shipping_and_payment()
    background('review')
    app.check('review item count after resume', lambda: app.text('itemNumberTV'), '2 Items')
    app.check('review total after resume', lambda: money(app.text('totalAmountTV')), price * 2 + DHL_STANDARD)
    app.tap('paymentBtn')
    app.check('order confirmation', lambda: app.text('completeTV'), 'Checkout Complete')
    background('confirmation')
    app.check('confirmation after resume', lambda: app.text('completeTV'), 'Checkout Complete')
    app.tap('shoopingBt')  # sic: the app's own resource id
    app.on_catalog()
    app.tap('cartRL')
    app.check('cart empty after the one order', lambda: app.text('noItemTitleTV'), 'No Items')
