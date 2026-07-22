# Project: Line Orchestrator — Autonomous Vehicle Orchestration Digital Twin

## Context

We are building a Digital Twin and Orchestration Platform for automotive production-line manufacturing operations.

The long-term objective is to replace manual vehicle movement performed by drivers with autonomous vehicle movement using a third-party infrastructure-based AVM (Autonomous Vehicle Movement) system.

The AVM vendor provides:

- Infrastructure LiDAR perception
- Localization
- Motion planning
- Vehicle control
- Autonomous driving

The platform being built in this repository is NOT an autonomous driving system.

The platform is responsible for:

- Manufacturing process orchestration
- Vehicle tracking
- Mission creation
- Bay allocation
- Queue management
- WIP management
- Traffic management
- Digital Twin capabilities
- Future simulation capability

The platform sits between:

MES <-> Orchestrator/Digital Twin <-> AVM

---

# Manufacturing Flow

Current production flow:

FA3
-> RIGS
-> VAL
-> WATER_TEST
-> CAL
-> ROAD_TEST
-> HOC
-> DISPATCH

Additional locations:

- DSS
- Audit No Touch
- SV Centre Console
- Carbon Bonnet
- M-REC
- BIW Workshop
- Minor Rec
- Major Rec
- Block 68
- PQ Red Bays
- Quality Hold

---

# Key Principles

1. Manufacturing workflow logic belongs in this platform.
2. Vehicle autonomy belongs to the AVM vendor.
3. MES is the source of truth for production processes.
4. This platform is the command and control layer.
5. Future simulation must be possible using the same model.

---

# Target Architecture

MES
|
v

Orchestration Layer
|
+-- Workflow Engine
+-- Bay Allocation Engine
+-- Queue Management Engine
+-- Traffic Management Engine
+-- Mission Generator

|
v

Digital Twin Layer
|
+-- Factory Representation
+-- Vehicle Tracking
+-- State Management
+-- KPI Engine
+-- Simulation

|
v

AVM Integration Layer
|
v

Vehicle

---

# Technology Stack

Backend:
- Python 3.12+
- FastAPI

Database:
- PostgreSQL

ORM:
- SQLAlchemy

Validation:
- Pydantic v2

Realtime Messaging:
- AWS EventBridge
- AWS SQS

Caching:
- Redis

Frontend:
- React (future)
- Streamlit (initial prototype)

Simulation:
- SimPy

Cloud:
- AWS

Deployment:
- ECS Fargate

Monitoring:
- CloudWatch

Infrastructure:
- Terraform (future)

Testing:
- Pytest

---

# Domain Model

## Vehicle

Represents a production vehicle.

Properties: id, vin, current_location, destination, status, x_coordinate, y_coordinate, speed, heading, mission_id

Statuses: WAITING, READY, MOVING, PROCESSING, COMPLETE, FAULTED

## Station

Represents process stations (FA3, RIGS, VAL, WATER_TEST, CAL, HOC, BLOCK68, ...).

Properties: id, station_name, x_coordinate, y_coordinate, status, capacity

## Bay

Represents individual processing bays (VAL_01, VAL_02, VAL_03, ...).

Properties: id, station_id, status, occupied_vehicle

## Queue

Represents waiting areas (Q1, Q2, Q3).

Properties: id, capacity, current_count

## Mission

Represents an AV movement request (e.g. CAR001: RIGS -> VAL).

Properties: mission_id, vehicle_vin, source, destination, status, created_at, completed_at

Statuses: CREATED, ASSIGNED, MOVING, COMPLETED, FAILED

---

# Design Rules

When generating code:

1. Follow Clean Architecture.
2. Separate: API layer, Service layer, Domain layer, Data layer.
3. No business logic inside FastAPI routes.
4. All logic must exist in services.
5. Every operation must be unit testable.
6. Use dependency injection.
7. Use repository pattern.
8. Use type hints everywhere.
9. Use dataclasses where appropriate.
10. Generate production-grade code.
11. Avoid shortcuts and temporary hacks.

---

# Orchestrator Responsibilities

The orchestrator decides: where vehicles go next, when vehicles move, queue allocation, bay allocation, traffic reservation, WIP placement.

The orchestrator does NOT: drive vehicles, perform localization, detect obstacles.

---

# AVM Abstraction

Always implement the AVM vendor through an interface (AvmClient: send_mission(), mission_status(), vehicle_status()).

Never couple business logic directly to the AVM vendor's APIs.

---

# MES Abstraction

Implement MES through an adapter (MesClient: vehicle_completed_process(), next_process(), quality_result()).

Support mock MES first.

---

# Factory Digital Twin

Build the Digital Twin as a live representation of: vehicles, bays, queues, road segments, stations.

The Digital Twin must always be able to answer:

- Where is every vehicle?
- What is every vehicle doing?
- Which bays are occupied?
- Which queues are full?
- What is the current WIP?

---

# Simulation Requirements

Future support: (1) Human drivers, (2) Autonomous fleet, (3) Mixed operations. Use SimPy. Build simulation components independently from runtime services.

---

# Initial Milestones

Milestone 1 — Basic API: POST/GET /vehicles, /stations, /missions
Milestone 2 — Process Completion: POST /process-complete {"vin","station"} -> {"next_station","mission_created"}
Milestone 3 — Bay Allocation Engine: RIGS complete -> find free VAL bay -> create mission
Milestone 4 — Queue Engine: if destination unavailable, allocate queue
Milestone 5 — AVM Integration: replace mocked AVM service
Milestone 6 — MES Integration: replace mocked MES adapter

---

# Coding Style

Generate: fully runnable code, complete imports, unit tests, docstrings, typing, logging.

When making architectural decisions: favor maintainability over simplicity.

Act as: Principal Software Architect + Staff Software Engineer.

Challenge poor architectural decisions and suggest better alternatives.
