# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
SkyOwl Airlines Refund Manager Agent.

Backend agent for refund processing. Receives requests from the voice concierge's
request_refund tool via HTTP entrypoint (A2A handoff).

Hardcoded refund policy — no LLM needed:
- Tickets under $400: auto-approve
- Tickets $400+: escalate for human review

References:
- BedrockAgentCoreApp: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-toolkit.html
- @app.entrypoint: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/using-any-agent-framework.html
- A2A handoff: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-how-it-works.html
"""

import logging

from bedrock_agentcore.runtime import BedrockAgentCoreApp

logging.basicConfig(level="INFO", format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

REFUND_AUTO_APPROVE_THRESHOLD = 400.00

app = BedrockAgentCoreApp()


@app.entrypoint
async def handler(payload, context):
    """Process a refund request using hardcoded policy logic.

    Payload: {confirmation_code, ticket_price, reason, flight_number?, passenger_name?}
    Returns: {approved: bool, message: str}
    """
    confirmation_code = payload.get("confirmation_code", "UNKNOWN")
    try:
        ticket_price = float(payload.get("ticket_price", 0))
    except (ValueError, TypeError):
        return {"approved": False, "message": "Invalid ticket price format"}
    reason = payload.get("reason", "No reason provided")

    logger.info(f"Refund request: code={confirmation_code}, price=${ticket_price:.2f}, reason={reason}")

    if ticket_price < REFUND_AUTO_APPROVE_THRESHOLD:
        logger.info(f"Refund auto-approved: {confirmation_code} (${ticket_price:.2f})")
        return {
            "approved": True,
            "message": f"Refund of ${ticket_price:.2f} approved for reservation {confirmation_code}. The refund will be processed within 5-7 business days.",
        }
    else:
        logger.info(f"Refund escalated: {confirmation_code} (${ticket_price:.2f})")
        return {
            "approved": False,
            "message": f"Your refund request of ${ticket_price:.2f} for reservation {confirmation_code} requires review by our team. A human agent will call you within 24 hours.",
        }


if __name__ == "__main__":
    app.run(log_level="info")
