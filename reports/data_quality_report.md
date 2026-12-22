# Zippto Night Owl – Data Quality Audit

## Record counts
- **Raw Rows:** 340249
- **Raw Exact Duplicate Rows:** 1133
- **Raw Ist Timestamp Rows App:** 238025
- **Raw Utc Timestamp Rows Legacy Pos:** 102224
- **Test Rows Removed:** 917
- **Duplicate Order Ids Found:** 3685
- **Duplicate Order Rows Removed:** 3685
- **Duplicate Groups With Timestamp Mismatch:** 0
- **Duplicate Groups With Business Field Mismatch:** 0
- **City Variants Normalized:** 100931
- **Cancelled Rows Removed:** 8661
- **Unsupported Status Rows Removed:** 0
- **Cleaned Transaction Rows Delivered Plus Refunds:** 326986
- **Delivered Orders:** 316981
- **Refund Rows:** 10005
- **Refund Rows With Matching Delivered Parent:** 10005
- **Refund Rows Without Matching Delivered Parent:** 0
- **City Rows Normalized Or Canonical:** 340249
- **Night Definition:** 00:00 <= local IST hour < 04:00

## Delivered orders by canonical city
- Bengaluru: 107,135
- Gurugram: 56,772
- Hyderabad: 56,044
- Mumbai: 97,030

## Data quality & referential checks
- **Missing Required Fields:** 0
- **Delivered Missing Delivered Minutes:** 0
- **Delivered Non Positive Gmv:** 0
- **Refund Non Negative Gmv:** 0
- **Negative Discount Rows:** 0
- **Negative Delivery Fee Rows:** 0
- **Non Positive Promised Minutes:** 0
- **Promo Code Null Rows:** 269996
- **Unmatched Customer Ids:** 0
- **Unmatched Store Ids:** 0
- **Unmatched Rider Ids:** 0

## Cleaning decisions
- Test rows removed before deduplication.
- Duplicate order IDs resolved by preferring app over legacy_pos; app timestamps are already IST.
- Refund rows remain separate negative transactions and are linked using the -R suffix convention.
- Cancelled rows excluded; delivered orders and refunds exported separately.

## Timestamp rules
- `app`: already IST; no offset applied.
- `legacy_pos`: parsed as UTC and converted to Asia/Kolkata.
- Night: 00:00 inclusive to 04:00 exclusive IST.
