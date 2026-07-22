"""API-level tests for Milestone 1 endpoints."""

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_vehicle_crud_flow(client: TestClient) -> None:
    resp = client.post("/vehicles", json={"vin": "CAR001", "current_location": "FA3"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["vin"] == "CAR001"
    assert body["status"] == "WAITING"

    assert client.post("/vehicles", json={"vin": "CAR001"}).status_code == 409

    resp = client.get("/vehicles")
    assert resp.status_code == 200
    assert len(resp.json()) == 1

    assert client.get("/vehicles/CAR001").status_code == 200
    assert client.get("/vehicles/GHOST").status_code == 404


def test_station_endpoints(client: TestClient) -> None:
    resp = client.post("/stations", json={"station_name": "VAL", "capacity": 3})
    assert resp.status_code == 201
    assert client.post("/stations", json={"station_name": "VAL"}).status_code == 409

    resp = client.get("/stations")
    assert [s["station_name"] for s in resp.json()] == ["VAL"]


def test_bay_endpoints(client: TestClient) -> None:
    client.post("/stations", json={"station_name": "VAL"})

    resp = client.post("/bays", json={"bay_name": "VAL_01", "station_name": "VAL"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["bay_name"] == "VAL_01"
    assert body["status"] == "FREE"
    assert body["occupied_vehicle_vin"] is None

    assert (
        client.post(
            "/bays", json={"bay_name": "VAL_01", "station_name": "VAL"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/bays", json={"bay_name": "VAL_02", "station_name": "MARS"}
        ).status_code
        == 404
    )

    resp = client.get("/bays")
    assert [b["bay_name"] for b in resp.json()] == ["VAL_01"]


def test_queue_endpoints(client: TestClient) -> None:
    client.post("/stations", json={"station_name": "VAL"})

    resp = client.post(
        "/queues", json={"queue_name": "Q1", "station_name": "VAL", "capacity": 3}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["queue_name"] == "Q1"
    assert body["capacity"] == 3
    assert body["current_count"] == 0

    assert (
        client.post(
            "/queues", json={"queue_name": "Q1", "station_name": "VAL"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/queues", json={"queue_name": "Q2", "station_name": "MARS"}
        ).status_code
        == 404
    )

    resp = client.get("/queues")
    assert [q["queue_name"] for q in resp.json()] == ["Q1"]


def test_mission_end_to_end(client: TestClient) -> None:
    client.post("/vehicles", json={"vin": "CAR001", "current_location": "RIGS"})
    client.post("/stations", json={"station_name": "RIGS"})
    client.post("/stations", json={"station_name": "VAL"})

    resp = client.post(
        "/missions",
        json={"vehicle_vin": "CAR001", "source": "RIGS", "destination": "VAL"},
    )
    assert resp.status_code == 201
    mission = resp.json()
    assert mission["status"] == "ASSIGNED"  # mock AVM accepts instantly

    # twin reflects the movement request
    vehicle = client.get("/vehicles/CAR001").json()
    assert vehicle["destination"] == "VAL"
    assert vehicle["mission_id"] == mission["mission_id"]

    assert client.get(f"/missions/{mission['mission_id']}").status_code == 200
    assert client.get("/missions/MSN-NOPE").status_code == 404

    # unknown station rejected
    resp = client.post(
        "/missions",
        json={"vehicle_vin": "CAR001", "source": "RIGS", "destination": "MARS"},
    )
    assert resp.status_code == 404
