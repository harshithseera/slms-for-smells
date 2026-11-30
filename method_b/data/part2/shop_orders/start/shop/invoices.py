from shop.orders import Order
from shop.checkout import Receipt


def _amount(value: float, negative: bool = False) -> str:
    text = f"{value:.2f}"
    if negative:
        return "-" + text
    return text


def _format_row(sku: str, name: str, quantity: int, unit_price: float, total: float) -> str:
    return f"{sku},{name},{quantity},{unit_price:.2f},{total:.2f}"


def _item_rows(order: Order) -> list:
    rows = []
    for i in range(len(order.lines)):
        rows.append((
            order.lines[i].product.sku,
            order.lines[i].product.name,
            order.lines[i].quantity,
            order.lines[i].product.unit_price,
            order.lines[i].line_total(),
        ))
    return rows


def _compose(order: Order, receipt: Receipt) -> tuple:
    text = []
    csv = []

    # headers
    text.append(f"Order {order.order_id}")
    csv.append("sku,name,quantity,unit_price,line_total")

    # item rows
    rows = _item_rows(order)
    for sku, name, quantity, unit_price, total in rows:
        item_text = f"{name} x{quantity} @ {unit_price:.2f} = {total:.2f}"
        text.append(item_text)

    for sku, name, quantity, unit_price, total in rows:
        item_csv = _format_row(sku, name, quantity, unit_price, total)
        csv.append(item_csv)

    # amounts
    subtotal = receipt.breakdown.subtotal
    discount = receipt.breakdown.discount
    tax = receipt.breakdown.tax
    shipping = receipt.shipping
    grand_total = receipt.grand_total

    # text totals
    subtotal_line = f"Subtotal: {_amount(subtotal)}"
    text.append(subtotal_line)
    discount_line = f"Discount: {_amount(discount, True)}"
    text.append(discount_line)
    tax_line = f"Tax: {_amount(tax)}"
    text.append(tax_line)
    shipping_line = f"Shipping: {_amount(shipping)}"
    text.append(shipping_line)
    total_line = f"Total: {_amount(grand_total)}"
    text.append(total_line)

    # csv totals
    subtotal_row = f",,,subtotal,{_amount(subtotal)}"
    csv.append(subtotal_row)
    discount_row = f",,,discount,{_amount(discount)}"
    csv.append(discount_row)
    tax_row = f",,,tax,{_amount(tax)}"
    csv.append(tax_row)
    shipping_row = f",,,shipping,{_amount(shipping)}"
    csv.append(shipping_row)
    total_row = f",,,total,{_amount(grand_total)}"
    csv.append(total_row)

    # sanity: both documents carry the same number of item rows
    text_rows = len(text) - 6
    csv_rows = len(csv) - 6
    if text_rows != csv_rows:
        raise AssertionError("row count mismatch")

    return text, csv


def render_text(order: Order, receipt: Receipt) -> str:
    return "\n".join(_compose(order, receipt)[0])


def render_csv(order: Order, receipt: Receipt) -> str:
    return "\n".join(_compose(order, receipt)[1])
