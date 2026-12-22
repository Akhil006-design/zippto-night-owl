# Zippto Night Owl – Stage 02 Business Answers

| # | Metric | Value | Denominator | Explanation |
|---:|---|---|---|---|
| 1 | Total delivered orders (all 16 weeks) | 316,981 | All cleaned delivered orders (16 weeks) | Count of unique non-test DELIVERED orders after deduplication. |
| 2 | Net GMV by city since launch (ranked) | 1. Bengaluru: INR 32,123,771.74; 2. Mumbai: INR 29,164,027.49; 3. Gurugram: INR 17,017,372.66; 4. Hyderabad: INR 16,815,852.52 | Delivered orders & linked refunds on/after 2026-09-28 00:00 IST | Sum of delivered GMV minus absolute refunded GMV (refunds linked via parent_order_id). |
| 3 | Night order share since launch | 16.89% | 173,726 delivered orders since launch | 29,343 night orders (00:00-04:00 IST) / 173,726 total orders since launch. |
| 4 | Average Order Value (GMV) since launch (Night vs Day) | Night: INR 475.08 | Day: INR 575.30 | Night: 29,343 orders | Day: 144,383 orders | Mean gross GMV per delivered order since launch. |
| 5 | On-time delivery % since launch (Night vs Day) | Night: 80.31% | Day: 66.58% | Night: 29,343 orders | Day: 144,383 orders | Share of delivered orders with delivered_minutes <= promised_minutes. |
| 6 | Contribution margin per order since launch (Night vs Day) | Night: INR -21.52 | Day: INR 97.17 | Night: 29,343 orders | Day: 144,383 orders | Net revenue - rider cost - packaging (INR 7) - night store cost (896 store-nights * INR 2,300). |
| 7 | City with most negative night contribution margin per order | Hyderabad (INR -52.14/order) | 5,061 night orders in Hyderabad | City-level night CM including all 4 night-enabled stores * 56 nights (224 store-nights/city). |
| 8 | Night repeat rate since launch | 85.72% | 8,968 customers with >=1 night order since launch | 7,687 customers placed >=2 night orders / 8,968 night customers. |
| 9 | Refund rate since launch (Night vs Day) | Night: 2.72% | Day: 1.81% | Night GMV: INR 13,940,154.26 | Day GMV: INR 83,063,651.18 | Absolute refunded GMV (linked to parent order's night/day & launch date) divided by delivered GMV. |
| 10 | Duplicate order rows removed during cleaning | 3,685 | Non-test raw rows (339,332) | Repeated order_id rows removed after test-order filtering, preferring app over legacy_pos. |
| 11 | Raw rows with timestamps stamped in UTC | 102,224 | All raw orders.csv rows (340,249) | Count of raw rows from source_system = 'legacy_pos' (UTC-stamped); 97,535 retained in cleaned transactions. |
| 12 | Experiment: night orders per assigned user & % lift | Free delivery: 0.7467 | Control: 0.6501 | Lift: +14.85% | Free delivery: 21,098 | Control: 20,902 | 15,754 treatment orders vs 13,589 control orders (95% CI lift: [10.30%, 19.41%], p=1.66e-10). |
