# Firebase Analytics iOS Online Sales & Ecommerce Events

This guide focuses on integrating the 14 recommended online sales and ecommerce
conversion events into iOS applications (Swift and Objective-C) using Google
Analytics for Firebase (GA4F).

## Table of Contents

-   [When to Use This Guide](#when-to-use-this-guide) (Lines 17–38)
-   [Recommended Online Sales Events](#recommended-online-sales-events) (Lines 40–139)
-   [Integration Steps](#integration-steps) (Lines 143–194)
-   [Code Examples (Swift)](#code-examples-swift) (Lines 198–399)
-   [Code Examples (Objective-C)](#code-examples-objective-c) (Lines 403–428)
-   [Critical Gotchas & Troubleshooting](#critical-gotchas-troubleshooting) (Lines 432–464)
-   [Documentation URLs](#documentation-urls) (Lines 468–482)

## When to Use This Guide

Use this guide when instrumenting ecommerce or online sales user flows on iOS,
including catalog exploration, item detail views, shopping cart interactions,
checkout steps, and purchase/refund confirmations in SwiftUI or UIKit.

These recommended events populate the **Ecommerce purchases** report in Google
Analytics and serve as essential conversion signals for Google Ads App
campaigns.

> [!NOTE]
>
> **Ecommerce Purchases vs. StoreKit In-App Purchases (IAP):**
>
> *   For digital goods or subscriptions purchased through Apple App Store
>     In-App Purchases:
>     *   **StoreKit 1:** The SDK automatically logs in-app purchase events
>         (`in_app_purchase`); no manual event logging is required.
>     *   **StoreKit 2:** Use `Analytics.logTransaction(transaction)`.
> *   For physical goods, services, or ecommerce sales (e.g. credit card, Apple
>     Pay, external checkout), use
>     `Analytics.logEvent(AnalyticsEventPurchase, parameters: ...)`.

## Recommended Online Sales Events

Google Analytics recommends the following 14 online sales events (specified in
[GA4 Recommended Events](https://support.google.com/analytics/answer/9267735)
and the
[FirebaseAnalytics Swift Constants Reference](https://firebase.google.com/docs/reference/swift/firebaseanalytics/api/reference/Constants)):

| Swift Constant                  | Objective-C Constant       | Trigger When | Key Parameters                     |
| :------------------------------ | :------------------------- | :----------- | :--------------------------------- |
| `AnalyticsEventAddPaymentInfo`  | `kFIREventAddPaymentInfo`  | User submits | `AnalyticsParameterCoupon`,        |
:                                 :                            : payment info : `AnalyticsParameterCurrency`,      :
:                                 :                            : during       : `AnalyticsParameterItems`,         :
:                                 :                            : checkout     : `AnalyticsParameterPaymentType`,   :
:                                 :                            :              : `AnalyticsParameterValue`          :
| `AnalyticsEventAddShippingInfo` | `kFIREventAddShippingInfo` | User submits | `AnalyticsParameterCoupon`,        |
:                                 :                            : shipping     : `AnalyticsParameterCurrency`,      :
:                                 :                            : info during  : `AnalyticsParameterItems`,         :
:                                 :                            : checkout     : `AnalyticsParameterShippingTier`,  :
:                                 :                            :              : `AnalyticsParameterValue`          :
| `AnalyticsEventAddToCart`       | `kFIREventAddToCart`       | User adds    | `AnalyticsParameterCurrency`,      |
:                                 :                            : item(s) to   : `AnalyticsParameterItems`,         :
:                                 :                            : shopping     : `AnalyticsParameterValue`          :
:                                 :                            : cart         :                                    :
| `AnalyticsEventAddToWishlist`   | `kFIREventAddToWishlist`   | User adds    | `AnalyticsParameterCurrency`,      |
:                                 :                            : item(s) to   : `AnalyticsParameterItems`,         :
:                                 :                            : wishlist     : `AnalyticsParameterValue`          :
| `AnalyticsEventBeginCheckout`   | `kFIREventBeginCheckout`   | User begins  | `AnalyticsParameterCoupon`,        |
:                                 :                            : the checkout : `AnalyticsParameterCurrency`,      :
:                                 :                            : flow         : `AnalyticsParameterItems`,         :
:                                 :                            :              : `AnalyticsParameterValue`          :
| `AnalyticsEventPurchase`        | `kFIREventPurchase`        | User         | `AnalyticsParameterTransactionID`  |
:                                 :                            : completes an : (required),                        :
:                                 :                            : ecommerce    : `AnalyticsParameterCurrency`,      :
:                                 :                            : purchase     : `AnalyticsParameterValue`,         :
:                                 :                            :              : `AnalyticsParameterItems`,         :
:                                 :                            :              : `AnalyticsParameterAffiliation`,   :
:                                 :                            :              : `AnalyticsParameterCoupon`,        :
:                                 :                            :              : `AnalyticsParameterShipping`,      :
:                                 :                            :              : `AnalyticsParameterTax`            :
| `AnalyticsEventRefund`          | `kFIREventRefund`          | User         | `AnalyticsParameterTransactionID`, |
:                                 :                            : receives or  : `AnalyticsParameterCurrency`,      :
:                                 :                            : requests a   : `AnalyticsParameterValue`,         :
:                                 :                            : refund       : `AnalyticsParameterItems`,         :
:                                 :                            :              : `AnalyticsParameterAffiliation`,   :
:                                 :                            :              : `AnalyticsParameterCoupon`,        :
:                                 :                            :              : `AnalyticsParameterShipping`,      :
:                                 :                            :              : `AnalyticsParameterTax`            :
| `AnalyticsEventRemoveFromCart`  | `kFIREventRemoveFromCart`  | User removes | `AnalyticsParameterCurrency`,      |
:                                 :                            : item(s) from : `AnalyticsParameterItems`,         :
:                                 :                            : shopping     : `AnalyticsParameterValue`          :
:                                 :                            : cart         :                                    :
| `AnalyticsEventSelectItem`      | `kFIREventSelectItem`      | User selects | `AnalyticsParameterItemListID`,    |
:                                 :                            : an item from : `AnalyticsParameterItemListName`,  :
:                                 :                            : a            : `AnalyticsParameterItems`          :
:                                 :                            : catalog/list :                                    :
| `AnalyticsEventSelectPromotion` | `kFIREventSelectPromotion` | User taps or | `AnalyticsParameterCreativeName`,  |
:                                 :                            : selects a    : `AnalyticsParameterCreativeSlot`,  :
:                                 :                            : promo banner : `AnalyticsParameterItems`,         :
:                                 :                            :              : `AnalyticsParameterPromotionID`,   :
:                                 :                            :              : `AnalyticsParameterPromotionName`  :
| `AnalyticsEventViewCart`        | `kFIREventViewCart`        | User views   | `AnalyticsParameterCurrency`,      |
:                                 :                            : shopping     : `AnalyticsParameterItems`,         :
:                                 :                            : cart         : `AnalyticsParameterValue`          :
| `AnalyticsEventViewItem`        | `kFIREventViewItem`        | User views a | `AnalyticsParameterCurrency`,      |
:                                 :                            : product      : `AnalyticsParameterItems`,         :
:                                 :                            : detail       : `AnalyticsParameterValue`          :
:                                 :                            : page/view    :                                    :
| `AnalyticsEventViewItemList`    | `kFIREventViewItemList`    | User views a | `AnalyticsParameterItemListID`,    |
:                                 :                            : list/grid of : `AnalyticsParameterItemListName`,  :
:                                 :                            : products     : `AnalyticsParameterItems`          :
| `AnalyticsEventViewPromotion`   | `kFIREventViewPromotion`   | User views a | `AnalyticsParameterCreativeName`,  |
:                                 :                            : promotion    : `AnalyticsParameterCreativeSlot`,  :
:                                 :                            : banner on    : `AnalyticsParameterItems`,         :
:                                 :                            : screen       : `AnalyticsParameterPromotionID`,   :
:                                 :                            :              : `AnalyticsParameterPromotionName`  :

### Recommended Item Parameters

Every item in the repeated `AnalyticsParameterItems` array parameter should be
represented as a dictionary (`[String: Any]` in Swift, `NSDictionary*` in
Objective-C) with the following parameters (in Objective-C, parameter constants
follow the naming pattern `kFIRParameter<Name>`, e.g., `kFIRParameterItemID`):

Swift Parameter Constant          | Type   | Description              | Example
:-------------------------------- | :----- | :----------------------- | :------
`AnalyticsParameterItemID`        | String | Unique SKU or identifier | `"SKU_45678"`
`AnalyticsParameterItemName`      | String | Product name             | `"Google Pixel 9"`
`AnalyticsParameterItemCategory`  | String | Primary category         | `"Electronics"`
`AnalyticsParameterItemCategory2` | String | Subcategory (up to 5)    | `"Smartphones"`
`AnalyticsParameterItemBrand`     | String | Brand name               | `"Google"`
`AnalyticsParameterItemVariant`   | String | Variant or style         | `"Obsidian 256GB"`
`AnalyticsParameterPrice`         | Double | Unit price               | `799.00`
`AnalyticsParameterQuantity`      | Int    | Quantity                 | `1`
`AnalyticsParameterCoupon`        | String | Item-level coupon        | `"SUMMER20"`
`AnalyticsParameterDiscount`      | Double | Item-level discount      | `20.00`
`AnalyticsParameterIndex`         | Int    | Position in catalog/list | `1`
`AnalyticsParameterItemListID`    | String | Source list ID           | `"search_results"`
`AnalyticsParameterItemListName`  | String | Source list name         | `"Search Results"`
`AnalyticsParameterLocationID`    | String | Physical store ID        | `"store_sf_01"`
`AnalyticsParameterAffiliation`   | String | Store affiliation        | `"Google Store"`

--------------------------------------------------------------------------------

## Integration Steps

Follow these steps sequentially to implement online sales tracking.

### Step 1: Prerequisite Check

1.  Verify base Firebase configuration (`GoogleService-Info.plist` and
    `FirebaseAnalytics` / `FirebaseAnalyticsCore`, or
    `FirebaseAnalyticsWithoutAdIdSupport` on Firebase 11.x and earlier) has been
    set up via [knowledge_ios_setup.md](knowledge_ios_setup.md) and baseline
    compilation succeeds.
2.  Ensure `GoogleService-Info.plist` contains a valid `GOOGLE_APP_ID` (GMP App
    ID) matching the Bundle Identifier, and Google Analytics is enabled in the
    Firebase project.

### Step 2: Identify Ecommerce Touchpoints

Audit the iOS codebase (SwiftUI Views and UIKit ViewControllers) to identify all
ecommerce touchpoints:

*   **Catalog & Search:** Catalog views, category grids, promo carousels
    (`view_item_list`, `select_item`, `view_promotion`, `select_promotion`).
*   **Product Detail & Wishlist:** Product views, variant pickers, wishlist
    buttons (`view_item`, `add_to_wishlist`).
*   **Cart Actions:** Add to cart, view cart modal/view, remove item
    (`add_to_cart`, `view_cart`, `remove_from_cart`).
*   **Checkout Flow:** Start checkout, shipping method selection, payment
    selection (`begin_checkout`, `add_shipping_info`, `add_payment_info`).
*   **Order Completion & Refunds:** Confirmation view, receipt / invoice view,
    refund flow (`purchase`, `refund`).

### Step 3: Implement Event Logging

Systematically integrate the identified ecommerce events using the patterns
below.

#### Mandatory Guidelines:

*   **Always add a documentation link** as a comment immediately preceding each
    Firebase Analytics API method call:

    ```swift
    // https://firebase.google.com/docs/analytics/measure-ecommerce
    ```
*   **Repeated Items Parameter**: Construct items as an array of dictionaries
    (`[[String: Any]]`) passed under `AnalyticsParameterItems`.
*   **Currency Requirement**: Whenever `AnalyticsParameterValue` is supplied,
    `AnalyticsParameterCurrency` must also be supplied using a 3-letter ISO 4217
    code (e.g., `"USD"`).
*   **Do Not Use Method Swizzling**: Directly attach logging calls inside
    SwiftUI handlers (e.g., `.onAppear`, button actions) or UIKit view lifecycle
    / target-action methods.

--------------------------------------------------------------------------------

## Code Examples (Swift)

### 1. Catalog & Discovery (`view_item_list` & `select_item`)

```swift
import FirebaseAnalytics

let item1: [String: Any] = [
    AnalyticsParameterItemID: "SKU_1001",
    AnalyticsParameterItemName: "Wireless Headphones",
    AnalyticsParameterItemCategory: "Audio",
    AnalyticsParameterItemBrand: "Google",
    AnalyticsParameterPrice: 99.99,
    AnalyticsParameterIndex: 1
]

let item2: [String: Any] = [
    AnalyticsParameterItemID: "SKU_1002",
    AnalyticsParameterItemName: "Bluetooth Speaker",
    AnalyticsParameterItemCategory: "Audio",
    AnalyticsParameterItemBrand: "Google",
    AnalyticsParameterPrice: 149.99,
    AnalyticsParameterIndex: 2
]

// 1. View item list
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventViewItemList, parameters: [
    AnalyticsParameterItemListID: "audio_catalog",
    AnalyticsParameterItemListName: "Audio Products",
    AnalyticsParameterItems: [item1, item2]
])

// 2. Select item from list
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventSelectItem, parameters: [
    AnalyticsParameterItemListID: "audio_catalog",
    AnalyticsParameterItemListName: "Audio Products",
    AnalyticsParameterItems: [item1]
])
```

### 2. Promotions (`view_promotion` & `select_promotion`)

```swift
import FirebaseAnalytics

let promoItem: [String: Any] = [
    AnalyticsParameterItemID: "SKU_2001",
    AnalyticsParameterItemName: "Summer T-Shirt"
]

let promoParams: [String: Any] = [
    AnalyticsParameterPromotionID: "SUMMER_SALE_2026",
    AnalyticsParameterPromotionName: "Summer 2026 Clearance",
    AnalyticsParameterCreativeName: "hero_banner_summer",
    AnalyticsParameterCreativeSlot: "home_top_banner",
    AnalyticsParameterItems: [promoItem]
]

// 1. View promotion (impression)
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventViewPromotion, parameters: promoParams)

// 2. Select promotion (tap)
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventSelectPromotion, parameters: promoParams)
```

### 3. Product Detail & Cart (`view_item`, `add_to_cart`, `remove_from_cart`, `view_cart`, `add_to_wishlist`)

```swift
import FirebaseAnalytics

let item: [String: Any] = [
    AnalyticsParameterItemID: "SKU_1001",
    AnalyticsParameterItemName: "Wireless Headphones",
    AnalyticsParameterItemCategory: "Audio",
    AnalyticsParameterItemBrand: "Google",
    AnalyticsParameterItemVariant: "Black",
    AnalyticsParameterPrice: 99.99,
    AnalyticsParameterQuantity: 1
]

// 1. View item details
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventViewItem, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterItems: [item]
])

// 2. Add to cart
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventAddToCart, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterItems: [item]
])

// 3. Add to wishlist
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventAddToWishlist, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterItems: [item]
])

// 4. View shopping cart
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventViewCart, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterItems: [item]
])

// 5. Remove from cart
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventRemoveFromCart, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterItems: [item]
])
```

### 4. Checkout Funnel (`begin_checkout`, `add_shipping_info`, `add_payment_info`)

```swift
import FirebaseAnalytics

let cartItem: [String: Any] = [
    AnalyticsParameterItemID: "SKU_1001",
    AnalyticsParameterItemName: "Wireless Headphones",
    AnalyticsParameterPrice: 99.99,
    AnalyticsParameterQuantity: 1
]

// 1. Begin checkout
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventBeginCheckout, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterCoupon: "WELCOME10",
    AnalyticsParameterItems: [cartItem]
])

// 2. Add shipping info
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventAddShippingInfo, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterCoupon: "WELCOME10",
    AnalyticsParameterShippingTier: "Ground Shipping",
    AnalyticsParameterItems: [cartItem]
])

// 3. Add payment info
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventAddPaymentInfo, parameters: [
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 99.99,
    AnalyticsParameterCoupon: "WELCOME10",
    AnalyticsParameterPaymentType: "Apple Pay",
    AnalyticsParameterItems: [cartItem]
])
```

### 5. Purchase & Refund (`purchase`, `refund`)

```swift
import FirebaseAnalytics

let purchasedItem: [String: Any] = [
    AnalyticsParameterItemID: "SKU_1001",
    AnalyticsParameterItemName: "Wireless Headphones",
    AnalyticsParameterItemCategory: "Audio",
    AnalyticsParameterPrice: 99.99,
    AnalyticsParameterQuantity: 1
]

// 1. Ecommerce Purchase
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventPurchase, parameters: [
    AnalyticsParameterTransactionID: "T_2026_0924_001",
    AnalyticsParameterAffiliation: "Google Store",
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 114.99,
    AnalyticsParameterTax: 10.00,
    AnalyticsParameterShipping: 5.00,
    AnalyticsParameterCoupon: "SUMMER10",
    AnalyticsParameterItems: [purchasedItem]
])

// 2. Ecommerce Refund
// https://firebase.google.com/docs/analytics/measure-ecommerce
Analytics.logEvent(AnalyticsEventRefund, parameters: [
    AnalyticsParameterTransactionID: "T_2026_0924_001",
    AnalyticsParameterCurrency: "USD",
    AnalyticsParameterValue: 114.99,
    AnalyticsParameterItems: [purchasedItem]
])
```

--------------------------------------------------------------------------------

## Code Examples (Objective-C)

For Objective-C codebases, use the `kFIREvent*` and `kFIRParameter*` constants:

```objc
@import FirebaseAnalytics;

NSDictionary *item = @{
    kFIRParameterItemID: @"SKU_1001",
    kFIRParameterItemName: @"Wireless Headphones",
    kFIRParameterItemCategory: @"Audio",
    kFIRParameterPrice: @(99.99),
    kFIRParameterQuantity: @(1)
};

// https://firebase.google.com/docs/analytics/measure-ecommerce
[FIRAnalytics logEventWithName:kFIREventPurchase parameters:@{
    kFIRParameterTransactionID: @"T_100234",
    kFIRParameterAffiliation: @"Google Store",
    kFIRParameterCurrency: @"USD",
    kFIRParameterValue: @(109.99),
    kFIRParameterTax: @(10.00),
    kFIRParameterShipping: @(0.00),
    kFIRParameterItems: @[item]
}];
```

--------------------------------------------------------------------------------

## Critical Gotchas & Troubleshooting

1.  **Missing Currency with Value:**
    *   *Issue:* Supplying `AnalyticsParameterValue` without
        `AnalyticsParameterCurrency` prevents GA4 from computing monetization
        metrics.
    *   *Fix:* Always pair `AnalyticsParameterValue` with
        `AnalyticsParameterCurrency` (ISO 4217 standard 3-letter uppercase code,
        e.g. `"USD"`).
2.  **Repeated Items Array Requirement:**
    *   *Issue:* Item parameters must be passed inside `AnalyticsParameterItems`
        (`[[String: Any]]` in Swift, `@[NSDictionary *]` in Objective-C). Flat
        event-level item parameters are deprecated and ignored for ecommerce
        reporting.
3.  **Transaction ID Uniqueness:**
    *   *Issue:* Re-using transaction IDs causes Google Analytics to
        de-duplicate and discard subsequent transactions.
    *   *Fix:* Provide a unique `transaction_id` for every distinct purchase.
4.  **Real-Time Verification in DebugView:**
    *   *Configuration:* In Xcode, select **Product > Scheme > Edit Scheme...**,
        select **Run (Debug)**, go to the **Arguments** tab, and add
        `-FIRDebugEnabled` under **Arguments Passed On Launch**.
    *   *Verification:* Open the Firebase Console, go to **Analytics >
        DebugView**, and verify events and parameter dictionaries appear in real
        time.
    *   *Production Launch:* Remove `-FIRDebugEnabled` or pass
        `-FIRDebugDisabled` before releasing to the App Store.
5.  **Swift 6 Strict Concurrency:**
    *   *Note:* In Swift 6 projects with complete concurrency checking enabled,
        construct `[String: Any]` item dictionaries locally within the function
        or block that invokes `Analytics.logEvent` (or ensure execution occurs
        on `@MainActor`) to avoid `Sendable` warnings when passing heterogeneous
        dictionaries across concurrency domains.

--------------------------------------------------------------------------------

## Documentation URLs

| Event / Method           | Action         | Doc URL                                                                                      |
| :----------------------- | :------------- | :------------------------------------------------------------------------------------------- |
| All Ecommerce Events     | Measure        | <https://firebase.google.com/docs/analytics/measure-ecommerce>                               |
:                          : Ecommerce &    :                                                                                              :
:                          : Online Sales   :                                                                                              :
| `AnalyticsEventPurchase` | Log Purchase   | <https://firebase.google.com/docs/analytics/measure-ecommerce>                               |
:                          : Event          :                                                                                              :
| GA4 Recommended Events   | Official Event | <https://support.google.com/analytics/answer/9267735>                                        |
:                          : Specifications :                                                                                              :
| Swift Analytics          | Swift API      | <https://firebase.google.com/docs/reference/swift/firebaseanalytics/api/reference/Constants> |
: Constants                : Reference      :                                                                                              :
| Objective-C Analytics    | Objective-C    | <https://firebase.google.com/docs/reference/ios/firebaseanalytics/api/reference/Constants>   |
: Constants                : API Reference  :                                                                                              :
