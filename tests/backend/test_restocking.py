"""
Tests for restocking API endpoints and the augmented demand forecast fields.
"""
import pytest


class TestDemandForecastFields:
    """The demand forecast now exposes unit_cost and lead_time_days for restocking."""

    def test_demand_includes_cost_and_lead_time(self, client):
        """Each demand forecast should include numeric unit_cost and lead_time_days."""
        response = client.get("/api/demand")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0

        for forecast in data:
            assert "unit_cost" in forecast
            assert "lead_time_days" in forecast
            assert isinstance(forecast["unit_cost"], (int, float))
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["unit_cost"] >= 0
            assert forecast["lead_time_days"] >= 0


class TestRestockingEndpoints:
    """Test suite for restocking order creation and retrieval."""

    def _sample_payload(self):
        return {
            "budget": 10000,
            "items": [
                {
                    "item_sku": "WDG-001",
                    "item_name": "Industrial Widget Type A",
                    "quantity": 150,
                    "unit_cost": 42.5,
                    "lead_time_days": 14
                },
                {
                    "item_sku": "GSK-203",
                    "item_name": "High-Temperature Gasket",
                    "quantity": 100,
                    "unit_cost": 6.25,
                    "lead_time_days": 21
                }
            ]
        }

    def test_get_restocking_orders_returns_list(self, client):
        """The restocking orders endpoint always returns a list."""
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_create_restocking_order(self, client):
        """Creating a restocking order returns an order-shaped object."""
        response = client.post("/api/restocking/orders", json=self._sample_payload())
        assert response.status_code == 200

        order = response.json()
        assert order["order_number"].startswith("REST-")
        assert order["customer"] == "Internal Restocking"
        assert order["status"] == "Processing"
        assert order["actual_delivery"] is None
        assert len(order["items"]) == 2

        # Items are mapped to the standard order item shape.
        for item in order["items"]:
            assert set(["sku", "name", "quantity", "unit_price"]).issubset(item.keys())

    def test_total_value_calculation(self, client):
        """total_value equals the sum of quantity * unit_cost across items."""
        payload = self._sample_payload()
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 200

        order = response.json()
        expected_total = sum(i["quantity"] * i["unit_cost"] for i in payload["items"])
        assert abs(order["total_value"] - expected_total) < 0.01

    def test_max_lead_time_drives_expected_delivery(self, client):
        """max_lead_time_days is the max item lead time and expected_delivery is later than order_date."""
        payload = self._sample_payload()
        response = client.post("/api/restocking/orders", json=payload)
        order = response.json()

        expected_max_lead = max(i["lead_time_days"] for i in payload["items"])
        assert order["max_lead_time_days"] == expected_max_lead
        assert order["expected_delivery"] > order["order_date"]

    def test_created_order_appears_in_list(self, client):
        """A created order is retrievable via GET /api/restocking/orders."""
        create_response = client.post("/api/restocking/orders", json=self._sample_payload())
        created_id = create_response.json()["id"]

        list_response = client.get("/api/restocking/orders")
        assert list_response.status_code == 200
        ids = [o["id"] for o in list_response.json()]
        assert created_id in ids

    def test_empty_items_rejected(self, client):
        """An order with no items is rejected with a 400."""
        response = client.post("/api/restocking/orders", json={"budget": 5000, "items": []})
        assert response.status_code == 400
        assert "detail" in response.json()
