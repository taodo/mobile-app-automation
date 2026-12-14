# Hermes report: saucelabs 2.2.0 (25)

- Run: `20261213T1338510748561Z-replay` (replay, AI điều khiển: không, model calls: 0)
- Evidence: `D:\Project\mobile-app-automation\evidence\runs\20261213T1338510748561Z-replay`
- Thiết bị: {"serial": "emulator-5580", "android": "13", "api": "33", "model": "sdk_gphone64_x86_64"}
- Lịch sử so sánh: 4 run cũ hơn, cùng app và build (20261213T130635805971Z-exploratory .. 20261213T1333378708004Z-replay)

## Kết luận

- Verdict pytest của run này: **2 PASS, 3 FAIL, 0 ERROR, 0 SKIPPED**
- So với lịch sử: 2 tiếp tục PASS, 3 lỗi lặp lại, 0 lỗi mới, 0 đổi biểu hiện, 0 trước fail nay pass, 0 pass lần đầu, 0 thiếu kết quả
- Lỗi quen thuộc vẫn là FAIL.

| Test | Verdict | So với lịch sử | Run đối chiếu |
|---|---|---|---|
| `test_bolt_tshirt_cart_quantity_matches_selection` | FAIL_PRODUCT | Lỗi lặp lại | 20261213T1317213939318Z-replay, 20261213T1333378708004Z-replay |
| `test_cart_edits_keep_right_items_quantities_and_total` | PASS | Tiếp tục PASS | 20261213T1333378708004Z-replay |
| `test_checkout_review_follows_changed_quantity_and_order_empties_cart` | PASS | Tiếp tục PASS | 20261213T1333378708004Z-replay |
| `test_listed_product_opens_without_crash[2nd-position]` | FAIL_PRODUCT | Lỗi lặp lại | 20261213T1317213939318Z-replay, 20261213T1333378708004Z-replay |
| `test_listed_product_opens_without_crash[7th-position]` | FAIL_PRODUCT | Lỗi lặp lại | 20261213T1317213939318Z-replay, 20261213T1333378708004Z-replay |

## Từng lỗi

### `test_bolt_tshirt_cart_quantity_matches_selection`: FAIL_PRODUCT

- Thông báo: cart quantity: expected '1', got '10'
- Danh tính `9c7d50f4ab` (assertion): cart quantity: expected "1", got "10"
- Đã quan sát ở 4 run replay (tính tới run này), lần đầu 20261213T1317213939318Z-replay
- Evidence: [142-test_bolt_tshirt_cart_quantity_matches_selection-check.png](<../../../../runs/20261213T1338510748561Z-replay/142-test_bolt_tshirt_cart_quantity_matches_selection-check.png>), [142-test_bolt_tshirt_cart_quantity_matches_selection-check.xml](<../../../../runs/20261213T1338510748561Z-replay/142-test_bolt_tshirt_cart_quantity_matches_selection-check.xml>), [143-test_bolt_tshirt_cart_quantity_matches_selection-test_end.png](<../../../../runs/20261213T1338510748561Z-replay/143-test_bolt_tshirt_cart_quantity_matches_selection-test_end.png>), [143-test_bolt_tshirt_cart_quantity_matches_selection-test_end.xml](<../../../../runs/20261213T1338510748561Z-replay/143-test_bolt_tshirt_cart_quantity_matches_selection-test_end.xml>)

### `test_listed_product_opens_without_crash[2nd-position]`: FAIL_PRODUCT

- Thông báo: App crashed while waiting for element com.saucelabs.mydemoapp.android:id/productTV: java.lang.NullPointerException: Attempt to invoke virtual method 'int java.lang.Integer.intValue()' on a null object reference
- Danh tính `e01b5a1dcf` (crash): java.lang.NullPointerException: Attempt to invoke virtual method 'int java.lang.Integer.intValue()' on a null object reference @ ProductCatalogFragment.lambda$setAdapter$0$ProductCatalogFragment(ProductCatalogFragment.java:156)
- Đã quan sát ở 4 run replay (tính tới run này), lần đầu 20261213T1317213939318Z-replay
- Evidence: [crash-test_listed_product_opens_without_crash[2nd-position].log](<../../../../runs/20261213T1338510748561Z-replay/crash-test_listed_product_opens_without_crash[2nd-position].log>), [147-test_listed_product_opens_without_crash-2nd-position--test_e.png](<../../../../runs/20261213T1338510748561Z-replay/147-test_listed_product_opens_without_crash-2nd-position--test_e.png>), [147-test_listed_product_opens_without_crash-2nd-position--test_e.xml](<../../../../runs/20261213T1338510748561Z-replay/147-test_listed_product_opens_without_crash-2nd-position--test_e.xml>)
- Cùng exception từng thấy ở run exploratory (không tính là verdict): [crash-02-bike-price-asc.log](<../../../../runs/20261213T130635805971Z-exploratory/crash-02-bike-price-asc.log>) từ 20261213T130635805971Z-exploratory
- Cùng exception từng thấy ở run exploratory (không tính là verdict): [crash-03-green-backpack.log](<../../../../runs/20261213T130635805971Z-exploratory/crash-03-green-backpack.log>) từ 20261213T130635805971Z-exploratory

### `test_listed_product_opens_without_crash[7th-position]`: FAIL_PRODUCT

- Thông báo: App crashed while waiting for element com.saucelabs.mydemoapp.android:id/productTV: java.lang.ArrayIndexOutOfBoundsException: length=6; index=6
- Danh tính `fc0e8034ba` (crash): java.lang.ArrayIndexOutOfBoundsException: length=6; index=6 @ ProductCatalogFragment.lambda$setAdapter$0$ProductCatalogFragment(ProductCatalogFragment.java:156)
- Đã quan sát ở 4 run replay (tính tới run này), lần đầu 20261213T1317213939318Z-replay
- Evidence: [crash-test_listed_product_opens_without_crash[7th-position].log](<../../../../runs/20261213T1338510748561Z-replay/crash-test_listed_product_opens_without_crash[7th-position].log>), [151-test_listed_product_opens_without_crash-7th-position--test_e.png](<../../../../runs/20261213T1338510748561Z-replay/151-test_listed_product_opens_without_crash-7th-position--test_e.png>), [151-test_listed_product_opens_without_crash-7th-position--test_e.xml](<../../../../runs/20261213T1338510748561Z-replay/151-test_listed_product_opens_without_crash-7th-position--test_e.xml>)
- Cùng exception từng thấy ở run exploratory (không tính là verdict): [crash-01-bike-light.log](<../../../../runs/20261213T130635805971Z-exploratory/crash-01-bike-light.log>) từ 20261213T130635805971Z-exploratory

## Kiến thức mới rút ra từ run này

Không có gì mới để học từ run này (không candidate, lỗi hay locator nào chưa biết).

## Kiến thức cũ đã được runner dùng trong run này

Runner không dùng candidate nào trong run này.

## Candidate đang lưu cho build này

Chưa có.

## Ghi chú exploratory có trước run này (AI điều khiển, chỉ để tham khảo)

- 20261213T130635805971Z-exploratory step 29: F1 crash: tapping Sauce Labs Bike Light image (name-sorted catalog, position 7) at step 024 closed the app. logcat ArrayIndexOutOfBoundsException length=6 index=6 ProductCatalogFragment.java:156 (crash-01-bike-light.log). Precondition: cart held Backpack x2.
- 20261213T130635805971Z-exploratory step 94: F3 quantity: detail stepper showed 1, tapped Add to cart for Sauce Labs Bolt T-Shirt; badge 10, cart qty 10, 10 Items, $ 159.90 (steps 091-093). Expected 1 / $ 15.99.
- 20261213T130635805971Z-exploratory step 111: F2 crash: position 2 of the catalog crashes with NullPointerException ProductCatalogFragment.java:156 - Bike Light when price-ascending (step 108, crash-02) and Backpack (green) when name-ascending (step 110, crash-03).
