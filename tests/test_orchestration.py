"""API tests for Milestone 2: /process-complete and the event log."""

from fastapi.testclient import TestClient


def _setup_line(client: TestClient) -> None:
    for name in ("RIGS", "VAL", "DISPATCH"):
        client.post("/stations", json={"station_name": name})
    client.post("/vehicles", json={"vin": "CAR001", "current_location": "RIGS"})


def test_process_complete_routes_to_next_station(client: TestClient) -> None:
    """VAL has no bays/queues registered — legacy passthrough, kind='none'."""
    _setup_line(client)
    resp = client.post("/process-complete", json={"vin": "CAR001", "station": "RIGS"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["next_station"] == "VAL"
    assert body["mission_created"] is True
    assert body["mission_id"].startswith("MSN-")
    assert body["allocated_bay"] is None
    assert body["allocated_queue"] is None

    vehicle = client.get("/vehicles/CAR001").json()
    assert vehicle["destination"] == "VAL"
    assert vehicle["status"] == "READY"
    assert vehicle["mission_id"] == body["mission_id"]


def test_process_complete_at_end_of_flow_completes_vehicle(
    client: TestClient,
) -> None:
    _setup_line(client)
    client.post("/vehicles", json={"vin": "CAR002", "current_location": "DISPATCH"})
    resp = client.post(
        "/process-complete", json={"vin": "CAR002", "station": "DISPATCH"}
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "next_station": None,
        "mission_created": False,
        "mission_id": None,
        "allocated_bay": None,
        "allocated_queue": None,
    }
    assert client.get("/vehicles/CAR002").json()["status"] == "COMPLETE"


def test_twin_conflict_rejected(client: TestClient) -> None:
    """Vehicle is at RIGS; MES claiming completion at VAL is a twin
    inconsistency and must be rejected."""
    _setup_line(client)
    resp = client.post("/process-complete", json={"vin": "CAR001", "station": "VAL"})
    assert resp.status_code == 422
    assert "Twin conflict" in resp.json()["detail"]


def test_illegal_double_process_rejected(client: TestClient) -> None:
    """After routing, the vehicle is READY; a second process-complete would
    need READY -> READY, which the state machine forbids."""
    _setup_line(client)
    assert (
        client.post(
            "/process-complete", json={"vin": "CAR001", "station": "RIGS"}
        ).status_code
        == 200
    )
    resp = client.post("/process-complete", json={"vin": "CAR001", "station": "RIGS"})
    assert resp.status_code == 422


def test_unknown_vin_rejected(client: TestClient) -> None:
    _setup_line(client)
    resp = client.post("/process-complete", json={"vin": "GHOST", "station": "RIGS"})
    assert resp.status_code == 404


def test_process_complete_allocates_bay_when_registered(client: TestClient) -> None:
    _setup_line(client)
    client.post("/bays", json={"bay_name": "VAL_01", "station_name": "VAL"})

    resp = client.post("/process-complete", json={"vin": "CAR001", "station": "RIGS"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["allocated_bay"] == "VAL_01"
    assert body["allocated_queue"] is None

    bay = client.get("/bays").json()[0]
    assert bay["status"] == "OCCUPIED"
    assert bay["occupied_vehicle_vin"] == "CAR001"

    mission = client.get(f"/missions/{body['mission_id']}").json()
    assert mission["destination"] == "VAL_01"


def test_process_complete_falls_back_to_queue_when_bays_full(
    client: TestClient,
) -> None:
    _setup_line(client)
    client.post("/bays", json={"bay_name": "VAL_01", "station_name": "VAL"})
    client.post(
        "/queues", json={"queue_name": "Q1", "station_name": "VAL", "capacity": 2}
    )
    client.post("/vehicles", json={"vin": "CAR002", "current_location": "RIGS"})

    client.post("/process-complete", json={"vin": "CAR001", "station": "RIGS"})
    resp = client.post("/process-complete", json={"vin": "CAR002", "station": "RIGS"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["allocated_bay"] is None
    assert body["allocated_queue"] == "Q1"
    assert client.get("/queues").json()[0]["current_count"] == 1


def test_process_complete_congestion_rejected_without_mutation(
    client: TestClient,
) -> None:
    """Bay and queue both full at VAL: the blocked vehicle is left exactly
    where it is, MES can retry later."""
    _setup_line(client)
    client.post("/bays", json={"bay_name": "VAL_01", "station_name": "VAL"})
    client.post(
        "/queues", json={"queue_name": "Q1", "station_name": "VAL", "capacity": 1}
    )
    client.post("/vehicles", json={"vin": "CAR002", "current_location": "RIGS"})
    client.post("/vehicles", json={"vin": "CAR003", "current_location": "RIGS"})
    client.post("/process-complete", json={"vin": "CAR001", "station": "RIGS"})  # bay
    client.post("/process-complete", json={"vin": "CAR002", "station": "RIGS"})  # queue

    resp = client.post("/process-complete", json={"vin": "CAR003", "station": "RIGS"})
    assert resp.status_code == 422

    vehicle = client.get("/vehicles/CAR003").json()
    assert vehicle["current_location"] == "RIGS"
    assert vehicle["status"] == "WAITING"
    assert vehicle["destination"] is None
    assert vehicle["mission_id"] is None


def test_event_log_records_the_full_story(client: TestClient) -> None:
    _setup_line(client)
    client.post("/process-complete", json={"vin": "CAR001", "station": "RIGS"})

    resp = client.get("/events", params={"entity_id": "CAR001"})
    assert resp.status_code == 200
    types = [e["event_type"] for e in resp.json()]
    assert "VEHICLE_REGISTERED" in types
    assert "PROCESS_COMPLETED" in types
    assert "STATUS_CHANGED" in types

    all_events = client.get("/events").json()
    assert any(e["event_type"] == "MISSION_CREATED" for e in all_events)
