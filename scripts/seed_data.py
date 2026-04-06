#!/usr/bin/env python3
"""
Seed DynamoDB with SkyOwl Airlines test data.

Table names derived from PROJECT_NAME env var:
  {PROJECT_NAME}Reservations, {PROJECT_NAME}Flights

Usage:
    python scripts/seed_data.py
    make deploy-application  (calls this after CDK deploy)
"""

import logging
import os
import sys

import boto3
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

REGION = os.environ.get("AWS_REGION", "us-east-1")
PROJECT = os.environ.get("PROJECT_NAME", "SkyOwlTac")
RESERVATIONS_TABLE = f"{PROJECT}Reservations"
FLIGHTS_TABLE = f"{PROJECT}Flights"

# ---------------------------------------------------------------------------
# Seed data — SkyOwl Airlines demo scenario
#
# All 3 passengers are on the DELAYED OWL-101 (SFO → JFK, May 15).
# OWL-202 is the same route the following week (May 22) — rebooking option.
#
# Richard Hendricks (platinum, +1234567890) — test client caller, Memora match
# Monica Hall (gold) — eligible for changes
# Erlich Bachman (guest) — limited options
# ---------------------------------------------------------------------------

RESERVATIONS = [
    {
        "confirmation_code": "SKY111",
        "first_name": "Richard",
        "last_name": "Hendricks",
        "email": "richard@piedpiper.com",
        "phone_number": "+1234567890",
        "flight_number": "OWL-101",
        "departure": "SFO",
        "arrival": "JFK",
        "date": "2026-05-15",
        "seat": "14A",
        "ticket_status": "confirmed",
        "loyalty_status": "platinum",
    },
    {
        "confirmation_code": "SKY222",
        "first_name": "Monica",
        "last_name": "Hall",
        "email": "monica@raviga.com",
        "phone_number": "+12223334444",
        "flight_number": "OWL-101",
        "departure": "SFO",
        "arrival": "JFK",
        "date": "2026-05-15",
        "seat": "7C",
        "ticket_status": "confirmed",
        "loyalty_status": "gold",
    },
    {
        "confirmation_code": "SKY333",
        "first_name": "Erlich",
        "last_name": "Bachman",
        "email": "erlich@aviato.com",
        "phone_number": "+13334445555",
        "flight_number": "OWL-101",
        "departure": "SFO",
        "arrival": "JFK",
        "date": "2026-05-15",
        "seat": "22B",
        "ticket_status": "confirmed",
        "loyalty_status": "guest",
    },
]

FLIGHTS = [
    {
        "flight_number": "OWL-101",
        "departure": "SFO",
        "arrival": "JFK",
        "departure_time": "08:00",
        "arrival_time": "16:30",
        "gate": "B42",
        "flight_status": "delayed",
        "available_seats": ["14B", "14C", "22A"],
    },
    {
        "flight_number": "OWL-202",
        "departure": "SFO",
        "arrival": "JFK",
        "departure_time": "08:00",
        "arrival_time": "16:30",
        "gate": "A15",
        "flight_status": "on_time",
        "available_seats": ["3A", "3B", "15D", "20F"],
    },
]


def seed_tables():
    dynamodb = boto3.resource("dynamodb", region_name=REGION)
    res_table = dynamodb.Table(RESERVATIONS_TABLE)
    flights_table = dynamodb.Table(FLIGHTS_TABLE)

    for r in RESERVATIONS:
        res_table.put_item(Item=r)
        logger.info(
            f"Seeded reservation: {r['confirmation_code']} ({r['first_name']} {r['last_name']}, {r['loyalty_status']})"
        )

    for f in FLIGHTS:
        flights_table.put_item(Item=f)
        logger.info(
            f"Seeded flight: {f['flight_number']} ({f['departure']} → {f['arrival']}, {f['flight_status']})"
        )

    logger.info(
        f"Done — {len(RESERVATIONS)} reservations, {len(FLIGHTS)} flights in {RESERVATIONS_TABLE}/{FLIGHTS_TABLE}."
    )


if __name__ == "__main__":
    try:
        seed_tables()
    except Exception as e:
        logger.error(f"Seed failed: {e}")
        sys.exit(1)
