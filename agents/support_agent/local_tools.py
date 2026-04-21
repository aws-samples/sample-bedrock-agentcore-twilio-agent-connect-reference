# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
SkyOwl Airlines support agent local tools.

Local tools run inside the agent process — DynamoDB lookups and seat changes.

"Local tools" vs "Gateway tools": local tools are Python functions decorated
with @tool that execute in-process. Gateway tools (like check_flight_status)
are accessed via MCP client through Bedrock AgentCore Gateway.

Table names derive from PROJECT_NAME env var (e.g., SkyOwlTacReservations).

References:
- Strands @tool: https://strandsagents.com/docs/user-guide/concepts/tools/custom-tools/
- boto3 DynamoDB: https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/dynamodb/table/index.html
"""

import logging
import os

import boto3
from strands import tool

# Data compliance: All DynamoDB data is synthetic. See COMPLIANCE.md for data classification.

logger = logging.getLogger(__name__)

# Table names derived from PROJECT_NAME env var
# e.g., PROJECT_NAME=SkyOwlTac → SkyOwlTacReservations, SkyOwlTacFlights
_project = os.environ.get("PROJECT_NAME", "SkyOwlTac")
_dynamodb = boto3.resource(
    "dynamodb",
    region_name=os.environ.get("AWS_REGION", "us-east-1"),
)
_reservations_table = _dynamodb.Table(f"{_project}Reservations")
_flights_table = _dynamodb.Table(f"{_project}Flights")


@tool
def lookup_reservation(confirmation_code: str, last_name: str) -> dict:
    """Look up a SkyOwl Airlines reservation by confirmation code and last name.

    Args:
        confirmation_code: The reservation confirmation code (e.g., ABC123).
        last_name: The passenger's last name for verification.

    Returns:
        Reservation details dict, or error dict if not found.
    """
    try:
        # Normalize confirmation code to uppercase
        # Speech recognition may produce lowercase or spaces
        confirmation_code = confirmation_code.upper().replace(" ", "")
        response = _reservations_table.get_item(Key={"confirmation_code": confirmation_code})
        item = response.get("Item")

        if not item:
            return {"error": f"No reservation found for code {confirmation_code}."}

        if item.get("last_name", "").lower() != last_name.lower():
            return {"error": "Last name does not match. Please verify."}

        return {
            "confirmation_code": item["confirmation_code"],
            "first_name": item.get("first_name"),
            "last_name": item.get("last_name"),
            "email": item.get("email"),
            "phone_number": item.get("phone_number"),
            "flight_number": item.get("flight_number"),
            "departure": item.get("departure"),
            "arrival": item.get("arrival"),
            "date": item.get("date"),
            "seat": item.get("seat"),
            "ticket_status": item.get("ticket_status"),
            "loyalty_status": item.get("loyalty_status"),
        }
    except Exception as e:
        logger.error(f"Error looking up reservation {confirmation_code}: {e}")
        return {"error": f"Unable to look up reservation: {str(e)}"}


@tool
def lookup_available_seats(flight_number: str, last_name: str) -> dict:
    """Look up available seats for a flight.

    Read-only lookup — does not change any seat assignments.
    Call this before change_seat to show the customer their options.

    Args:
        flight_number: The flight number (e.g., OWL-101).
        last_name: Customer's last name for verification.

    Returns:
        Dict with available_seats list, or error dict.
    """
    try:
        flight_number = flight_number.upper().replace(" ", "")
        response = _flights_table.get_item(Key={"flight_number": flight_number})
        flight = response.get("Item")

        if not flight:
            return {"error": f"Flight {flight_number} not found."}

        return {
            "flight_number": flight_number,
            "available_seats": flight.get("available_seats", []),
        }
    except Exception as e:
        logger.error(f"Error looking up seats for {flight_number}: {e}")
        return {"error": f"Unable to look up seats: {str(e)}"}


@tool
def change_seat(
    confirmation_code: str,
    seat: str,
    requested_seat: str,
    available_seats: list[str],
) -> dict:
    """Change a passenger's seat assignment.

    Call lookup_available_seats first to get available seats, then call
    this with the customer's choice.

    Args:
        confirmation_code: The reservation confirmation code.
        seat: The passenger's current seat.
        requested_seat: The desired new seat.
        available_seats: Available seats from lookup_available_seats.

    Returns:
        Success dict with old and new seat, or error dict.
    """
    try:
        confirmation_code = confirmation_code.upper().replace(" ", "")

        if requested_seat not in available_seats:
            return {
                "error": f"Seat {requested_seat} is not available.",
                "available_seats": available_seats,
            }

        # Look up reservation to get flight_number
        res = _reservations_table.get_item(Key={"confirmation_code": confirmation_code})
        reservation = res.get("Item")
        if not reservation:
            return {"error": f"No reservation found for {confirmation_code}."}

        flight_number = reservation.get("flight_number")

        # Update reservation: assign new seat
        _reservations_table.update_item(
            Key={"confirmation_code": confirmation_code},
            UpdateExpression="SET seat = :new_seat",
            ExpressionAttributeValues={":new_seat": requested_seat},
        )

        # Update flight: remove requested seat, add released seat back
        updated_seats = [s for s in available_seats if s != requested_seat]
        updated_seats.append(seat)
        _flights_table.update_item(
            Key={"flight_number": flight_number},
            UpdateExpression="SET available_seats = :seats",
            ExpressionAttributeValues={":seats": updated_seats},
        )

        logger.info(f"Seat changed: {confirmation_code} from {seat} to {requested_seat}")

        return {
            "success": True,
            "confirmation_code": confirmation_code,
            "old_seat": seat,
            "new_seat": requested_seat,
            "flight_number": flight_number,
        }
    except Exception as e:
        logger.error(f"Error changing seat for {confirmation_code}: {e}")
        return {"error": f"Unable to change seat: {str(e)}"}
