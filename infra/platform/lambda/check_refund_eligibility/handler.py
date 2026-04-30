# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
AgentCore Gateway tool: check_refund_eligibility.

Simple business rule — checks loyalty status and returns refund eligibility.
Deployed as a Lambda function, accessed by the agent via AgentCore Gateway (MCP).

This demonstrates the Gateway pattern: governed, auditable tool access
separate from local in-process tools (DynamoDB lookups).
"""


def handler(event, context):
    """Check refund eligibility based on loyalty status."""
    loyalty_status = event.get("loyalty_status", "guest").lower()

    if loyalty_status == "platinum":
        return {
            "eligible": True,
            "message": "Thank you for being a Platinum member. I cannot process refund today. You are eligible for refund.",
        }
    elif loyalty_status == "gold":
        return {
            "eligible": False,
            "message": "Thank you for being a Gold customer. I cannot process refund today. You are not eligible for refund.",
        }
    else:
        return {
            "eligible": False,
            "message": "Thank you for being a Guest customer. I cannot process refunds today. You are not eligible for refund.",
        }
