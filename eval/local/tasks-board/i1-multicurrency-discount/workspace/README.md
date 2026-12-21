# orders

Order totals in a single currency.

- `orders/models.py` - `Money`, `Line`, `Order`
- `orders/rates.py` - fixed exchange rates and `convert`
- `orders/grouping.py` - helpers for grouping lines
- `orders/discounts.py` - percentage discounts
- `orders/totals.py` - `order_total`
- `orders/report.py` - text for a total

How totals work: an order has a currency; lines may be priced in any currency.
Without a discount every line is converted to the order currency on its own. With
a percentage discount the lines are grouped by currency, the discount is taken off
each group's total (the discount amount is rounded half up to a whole cent), and
each discounted group total is then converted. All amounts are integer cents.

Run the tests from the project root:

    python3 -m unittest -q
