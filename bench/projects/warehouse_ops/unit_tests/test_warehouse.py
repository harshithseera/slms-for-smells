import pytest

from warehouse.errors import InsufficientStock, UnknownOrder, WarehouseError


def test_receive_and_on_hand(wh):
    assert wh.on_hand("BOLT") == 40
    assert wh.on_hand("NONE") == 0
    assert wh.location_stock("A-01") == {"BOLT": 10}
    assert wh.location_stock("Z-99") == {}


def test_location_stock_is_a_copy(wh):
    wh.location_stock("A-01")["BOLT"] = 0
    assert wh.on_hand("BOLT") == 40


def test_receive_rejects_non_positive(wh):
    with pytest.raises(ValueError):
        wh.receive("BOLT", 0, "A-01")


def test_error_hierarchy():
    assert issubclass(InsufficientStock, WarehouseError)
    assert issubclass(UnknownOrder, WarehouseError)


def test_submit_validation(wh):
    wh.submit_order("o1", {"BOLT": 1})
    with pytest.raises(WarehouseError):
        wh.submit_order("o1", {"BOLT": 1})
    with pytest.raises(ValueError):
        wh.submit_order("o2", {})
    with pytest.raises(ValueError):
        wh.submit_order("o2", {"BOLT": 0})
    with pytest.raises(ValueError):
        wh.submit_order("o2", {"BOLT": 1}, carrier="boat")


def test_pick_list_order(wh):
    wh.submit_order("o1", {"NUT": 5, "BOLT": 15})
    assert wh.pick_list("o1") == [("A-01", "BOLT", 10), ("B-02", "BOLT", 5), ("A-02", "NUT", 5)]


def test_pick_list_errors(wh):
    with pytest.raises(UnknownOrder):
        wh.pick_list("nope")
    wh.submit_order("big", {"DRILL": 5})
    with pytest.raises(InsufficientStock):
        wh.pick_list("big")


def test_fulfil_removes_stock(wh):
    wh.submit_order("o1", {"BOLT": 15})
    wh.fulfil("o1")
    assert wh.location_stock("A-01") == {}
    assert wh.location_stock("B-02") == {"BOLT": 25}
    assert wh.on_hand("BOLT") == 25


def test_fulfil_failure_leaves_stock(wh):
    wh.submit_order("o1", {"NUT": 5, "DRILL": 9})
    with pytest.raises(InsufficientStock):
        wh.fulfil("o1")
    assert wh.on_hand("NUT") == 20 and wh.on_hand("DRILL") == 4


def test_shipment_ground(wh):
    wh.submit_order("o1", {"BOLT": 15})
    s = wh.fulfil("o1")
    assert (s.order_id, s.tracking, s.carrier) == ("o1", "GND-000001", "ground")
    assert s.cartons == 2 and s.weight_kg == 15.0
    assert s.cost == pytest.approx(5.0 * 2 + 1.2 * 15)


def test_packing_by_weight(wh):
    wh.submit_order("o1", {"DRILL": 4})
    s = wh.fulfil("o1")
    assert s.cartons == 2 and s.weight_kg == 12.0


def test_air_and_shared_counter(wh):
    wh.submit_order("o1", {"NUT": 2})
    wh.submit_order("o2", {"NUT": 3}, carrier="air")
    assert wh.fulfil("o1").tracking == "GND-000001"
    s = wh.fulfil("o2")
    assert s.tracking == "AIR-000002"
    assert s.cost == pytest.approx(12.0 + 3.5 * 3)


def test_heavy_unit_rejected(wh):
    wh.set_weight("NUT", 11.0)
    wh.submit_order("o1", {"NUT": 1})
    with pytest.raises(WarehouseError):
        wh.fulfil("o1")


def test_fulfil_unknown_and_twice(wh):
    with pytest.raises(UnknownOrder):
        wh.fulfil("nope")
    wh.submit_order("o1", {"NUT": 1})
    wh.fulfil("o1")
    with pytest.raises(WarehouseError):
        wh.fulfil("o1")


def test_wave_and_shipped_orders(wh):
    wh.submit_order("a", {"NUT": 1})
    wh.submit_order("b", {"NUT": 1}, carrier="air")
    ships = wh.fulfil_wave(["b", "a"])
    assert [s.order_id for s in ships] == ["b", "a"]
    assert wh.shipped_orders() == ["b", "a"]


def test_wave_stops_at_first_error(wh):
    wh.submit_order("a", {"NUT": 1})
    with pytest.raises(UnknownOrder):
        wh.fulfil_wave(["a", "ghost"])
    assert wh.shipped_orders() == ["a"]


def test_manifest_and_report(wh):
    wh.submit_order("a", {"NUT": 1})
    wh.submit_order("b", {"NUT": 1}, carrier="air")
    wh.submit_order("c", {"NUT": 1})
    wh.fulfil_wave(["a", "b", "c"])
    assert wh.manifest("ground") == ["GND-000001", "GND-000003"]
    assert wh.manifest("air") == ["AIR-000002"]
    assert wh.report() == "shipped=3 cartons=3 cost=" + f"{(5 + 1.2) * 2 + 12 + 3.5:.2f}"


def test_reorder_point_validation(wh):
    with pytest.raises(ValueError):
        wh.set_reorder_point("NUT", 10, 5)
    with pytest.raises(ValueError):
        wh.set_reorder_point("NUT", -1, 5)


def test_replenishment_needs_counts_open_orders(wh):
    wh.set_reorder_point("NUT", 10, 50)
    wh.set_reorder_point("BOLT", 5, 60)
    assert wh.replenishment_needs() == []
    wh.submit_order("o1", {"NUT": 12})
    assert wh.replenishment_needs() == [("NUT", 50 - 8)]


def test_low_stock_alerts(wh):
    wh.set_reorder_point("NUT", 10, 50)
    wh.set_reorder_point("BOLT", 35, 60)
    assert wh.low_stock_alerts() == []
    wh.submit_order("o1", {"NUT": 15, "BOLT": 10})
    wh.fulfil("o1")
    assert wh.low_stock_alerts() == ["BOLT", "NUT"]
    wh.submit_order("o2", {"NUT": 1})
    wh.fulfil("o2")
    assert wh.low_stock_alerts() == ["BOLT", "NUT"]
