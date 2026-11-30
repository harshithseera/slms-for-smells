from dataclasses import dataclass
from shop.errors import ShopError, UnknownProduct, OutOfStock


@dataclass
class Product:
    sku: str
    name: str
    unit_price: float
    category: str
    weight_kg: float


class Inventory:
    def __init__(self) -> None:
        self._products: dict[str, Product] = {}
        self._stock: dict[str, int] = {}

    def add_product(self, product: Product, stock: int = 0) -> None:
        if product.sku in self._products:
            raise ShopError(f"Product with SKU {product.sku} already exists.")
        self._products[product.sku] = product
        self._stock[product.sku] = stock

    def get(self, sku: str) -> Product:
        if sku not in self._products:
            raise UnknownProduct(f"Unknown product SKU: {sku}")
        return self._products[sku]

    def stock(self, sku: str) -> int:
        if sku not in self._products:
            raise UnknownProduct(f"Unknown product SKU: {sku}")
        return self._stock[sku]

    def restock(self, sku: str, quantity: int) -> None:
        if sku not in self._products:
            raise UnknownProduct(f"Unknown product SKU: {sku}")
        if quantity <= 0:
            raise ValueError("Restock quantity must be greater than 0.")
        self._stock[sku] += quantity

    def reserve(self, sku: str, quantity: int) -> None:
        self._move(sku, quantity, True)

    def release(self, sku: str, quantity: int) -> None:
        self._move(sku, quantity, False)

    def _move(self, sku: str, quantity: int, take: bool) -> None:
        if sku not in self._products:
            raise UnknownProduct(f"Unknown product SKU: {sku}")
        if take:
            if quantity <= 0:
                raise ValueError("Reserve quantity must be greater than 0.")
            if self._stock[sku] < quantity:
                raise OutOfStock(f"Not enough stock for SKU {sku}. Available: {self._stock[sku]}, requested: {quantity}")
            self._stock[sku] -= quantity
        else:
            if quantity <= 0:
                raise ValueError("Release quantity must be greater than 0.")
            self._stock[sku] += quantity
