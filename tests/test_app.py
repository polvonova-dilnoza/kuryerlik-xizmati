from concurrent.futures import ThreadPoolExecutor

import pytest

from app import CourierStore, RuleError, valid_weight


@pytest.fixture
def store(tmp_path):
    return CourierStore(tmp_path / "courier.sqlite3", seed=False)


def order_data(**changes):
    return {
        "customer": "Namuna oluvchi",
        "parcel": "Kitoblar",
        "pickup": "Namuna ombori 1",
        "dropoff": "Namuna ko‘chasi 25",
        "weight": 0.1,
        **changes,
    }


def dispatch(store):
    order = store.create_order(order_data())
    courier = store.create_courier({"name": "Namuna kuryer", "area": "Markaz"})
    shipment = store.create_shipment({"order_id": order, "courier_id": courier})
    return order, courier, shipment


@pytest.mark.parametrize(
    "value,expected",
    [(0.1, True), (30, True), (12.5, True), (0.09, False), (30.1, False),
     (0, False), (True, False), ("10", False), (float("nan"), False), (float("inf"), False)],
)
def test_valid_weight(value, expected):
    assert valid_weight(value) is expected


def test_requires_addresses_and_saves_order(store):
    with pytest.raises(RuleError, match="Yetkazish manzili"):
        store.create_order(order_data(dropoff="  "))
    assert not store.snapshot()["orders"]
    order = store.create_order(order_data())
    assert store.snapshot()["orders"][0]["status"] == "new"
    assert store.snapshot()["orders"][0]["id"] == order


def test_delivery_history_survives_reload(store):
    order, _, shipment = dispatch(store)
    store.update_shipment(shipment, {"status": "in_transit"})
    store.update_shipment(shipment, {"status": "delivered"})
    state = CourierStore(store.path, seed=False).snapshot()
    assert state["orders"][0]["id"] == order
    assert state["orders"][0]["status"] == "delivered"
    assert [event["status"] for event in state["events"]] == ["assigned", "in_transit", "delivered"]


def test_rejects_invalid_transition_and_empty_failure_reason(store):
    _, _, shipment = dispatch(store)
    with pytest.raises(RuleError, match="tartibga mos"):
        store.update_shipment(shipment, {"status": "delivered"})
    store.update_shipment(shipment, {"status": "in_transit"})
    with pytest.raises(RuleError, match="Sabab"):
        store.update_shipment(shipment, {"status": "failed", "note": " "})
    store.update_shipment(shipment, {"status": "failed", "note": "Qabul qiluvchi joyida yo‘q"})
    assert store.snapshot()["events"][-1]["note"] == "Qabul qiluvchi joyida yo‘q"


def test_address_edit_before_dispatch(store):
    order, _, shipment = dispatch(store)
    store.change_address(order, {"pickup": "Ombor 2", "dropoff": "Namuna ko‘chasi 18"})
    store.update_shipment(shipment, {"status": "in_transit"})
    with pytest.raises(RuleError, match="Manzilni"):
        store.change_address(order, {"pickup": "Ombor 3", "dropoff": "Namuna ko‘chasi 20"})
    assert store.snapshot()["orders"][0]["dropoff"] == "Namuna ko‘chasi 18"


def test_inactive_courier_cannot_be_assigned(store):
    order = store.create_order(order_data())
    courier = store.create_courier({"name": "Namuna kuryer", "area": "Markaz"})
    store.set_courier_activity(courier, {"active": False})
    with pytest.raises(RuleError, match="Faol kuryerni"):
        store.create_shipment({"order_id": order, "courier_id": courier})
    assert store.snapshot()["shipments"] == []


def test_courier_activity_tracks_open_shipments(store):
    _, courier, shipment = dispatch(store)
    with pytest.raises(RuleError, match="bajarilayotgan"):
        store.set_courier_activity(courier, {"active": False})
    store.update_shipment(shipment, {"status": "cancelled", "note": "Mijoz so‘rovi"})
    store.set_courier_activity(courier, {"active": False})
    assert store.snapshot()["couriers"][0]["active"] == 0


def test_two_dispatch_attempts_create_one_shipment(store):
    order = store.create_order(order_data())
    courier = store.create_courier({"name": "Namuna kuryer", "area": "Markaz"})

    def try_dispatch(_):
        try:
            return store.create_shipment({"order_id": order, "courier_id": courier})
        except RuleError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(try_dispatch, range(2)), key=lambda x: x or 0) == [None, 1]
    state = store.snapshot()
    assert len(state["shipments"]) == len(state["events"]) == 1
