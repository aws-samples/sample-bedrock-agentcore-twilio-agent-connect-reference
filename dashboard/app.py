# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
Dashboard FastAPI application — API routes and HTML serving.

Routes:
    GET /                                    → redirect to /dashboard
    GET /dashboard                           → HTML page (Twilio-styled, tabbed)
    GET /api/tables                          → DynamoDB reservations + flights
    GET /api/active-calls                    → Conversation Orchestrator active conversations
    GET /api/config                          → Dashboard configuration
    GET /api/twilio/{profile_id}             → All Twilio product data for a profile
    GET /api/twilio/conversation/{id}/messages → Messages for a specific conversation
"""

import base64
import logging
import os
import secrets
from typing import Any

import boto3
import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from dashboard.templates import get_dashboard_html

# For production: add authentication (Amazon Cognito or ALB OIDC) before exposing dashboard endpoints.

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------

PROJECT_NAME = os.environ.get("PROJECT_NAME", "SkyOwlSierra")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
PHONE_NUMBER = os.environ.get("TWILIO_PHONE_NUMBER", "")
CONVERSATION_CONFIG_ID = os.environ.get("TWILIO_CONVERSATION_CONFIGURATION_ID", "")

# Twilio API auth for Conversation Orchestrator/Memory calls
TWILIO_API_KEY = os.environ.get("TWILIO_API_KEY", "")
TWILIO_API_TOKEN = os.environ.get("TWILIO_API_SECRET", "")
TWILIO_AUTH = (TWILIO_API_KEY, TWILIO_API_TOKEN)
MAESTRO_BASE = "https://conversations.twilio.com/v2"
MEMORY_BASE = "https://memory.twilio.com/v1"

# Derive memory_store_id from Conversation Configuration (same approach as TAC SDK v0.0.3)
MEMORY_STORE_ID = ""
if CONVERSATION_CONFIG_ID and TWILIO_API_KEY and TWILIO_API_TOKEN:
    try:
        _resp = httpx.get(
            f"{MAESTRO_BASE}/ControlPlane/Configurations/{CONVERSATION_CONFIG_ID}",
            auth=TWILIO_AUTH,
            timeout=10.0,
        )
        if _resp.status_code == 200:
            MEMORY_STORE_ID = _resp.json().get("memoryStoreId", "")
            logger.info(f"Memory Store ID: {MEMORY_STORE_ID} (derived from Conversation Configuration)")
        else:
            logger.warning(f"Could not derive Memory Store ID (HTTP {_resp.status_code})")
    except Exception as e:
        logger.warning(f"Could not derive Memory Store ID: {e}")

RESERVATIONS_TABLE = f"{PROJECT_NAME}Reservations"
FLIGHTS_TABLE = f"{PROJECT_NAME}Flights"

# Dashboard authentication — basic auth. Falls back to TWILIO_API_KEY if DASHBOARD_PASSWORD not set.
DASHBOARD_PASSWORD = os.environ.get("DASHBOARD_PASSWORD") or TWILIO_API_KEY

# ---------------------------------------------------------------------------
# AWS clients
# ---------------------------------------------------------------------------

dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
logs_client = boto3.client("logs", region_name=AWS_REGION)

# ---------------------------------------------------------------------------
# Log group discovery (runs once at startup)
# ---------------------------------------------------------------------------

# TAC Server: query both CloudFront and Custom Domain log groups for unified view.
# Both stacks use their own log group; dashboard merges results by timestamp.
TAC_SERVER_LOG_GROUPS = [
    f"/ecs/{PROJECT_NAME}-tac-server",       # ServerCloudFront stack
    f"/ecs/{PROJECT_NAME}-cd-tac-server",    # ServerCustomDomain stack
]
logger.info(f"TAC server log groups: {TAC_SERVER_LOG_GROUPS}")

# Agent: derive from AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT
AGENT_LOG_GROUP = ""
_runtime_arn = os.environ.get("AGENTCORE_RUNTIME_ARN_SUPPORT_AGENT", "")
if _runtime_arn:
    _runtime_id = _runtime_arn.split("/")[-1]
    AGENT_LOG_GROUP = f"/aws/bedrock-agentcore/runtimes/{_runtime_id}-DEFAULT"
    logger.info(f"Agent log group: {AGENT_LOG_GROUP}")

# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(title="SkyOwl Dashboard", docs_url=None, redoc_url=None)

# For production: add authentication (Amazon Cognito or ALB OIDC) before exposing dashboard endpoints.


@app.middleware("http")
async def dashboard_basic_auth(request, call_next):
    """Basic auth on /dashboard paths. Skip /dashboard/health (ALB health check)."""
    if request.url.path.startswith("/dashboard") and request.url.path != "/dashboard/health":
        if not DASHBOARD_PASSWORD:
            return await call_next(request)

        auth = request.headers.get("Authorization", "")
        if auth.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth[6:]).decode("utf-8")
                _, password = decoded.split(":", 1)
                if secrets.compare_digest(password, DASHBOARD_PASSWORD):
                    return await call_next(request)
            except Exception:
                pass

        logger.warning(f"[AUTH] Dashboard auth failed from {request.client.host}")
        return Response(
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="SkyOwl Dashboard"'},
        )

    return await call_next(request)


@app.get("/", include_in_schema=False)
async def root():
    """Redirect root to dashboard."""
    return RedirectResponse(url="/dashboard")


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard():
    """Serve the dashboard HTML page."""
    config = {
        "project_name": PROJECT_NAME,
        "phone_number": PHONE_NUMBER,
        "reservations_table": RESERVATIONS_TABLE,
        "flights_table": FLIGHTS_TABLE,
        "aws_region": AWS_REGION,
        "server_log_group": TAC_SERVER_LOG_GROUPS[0],
        "agent_log_group": AGENT_LOG_GROUP,
    }
    return get_dashboard_html(config)


@app.get("/dashboard/health")
async def health():
    """Health check for ALB target group."""
    return {"status": "healthy"}


@app.get("/dashboard/api/tables")
async def get_tables():
    """Scan DynamoDB reservations and flights tables."""
    try:
        res_table = dynamodb.Table(RESERVATIONS_TABLE)
        flights_table = dynamodb.Table(FLIGHTS_TABLE)

        res_items = res_table.scan().get("Items", [])
        flight_items = flights_table.scan().get("Items", [])

        res_items.sort(key=lambda x: x.get("confirmation_code", ""))
        flight_items.sort(key=lambda x: x.get("flight_number", ""))

        return {
            "reservations": _clean_dynamo_items(res_items),
            "flights": _clean_dynamo_items(flight_items),
        }
    except Exception as e:
        logger.error(f"Failed to scan DynamoDB: {e}")
        return {"reservations": [], "flights": [], "error": str(e)}


@app.get("/dashboard/api/active-calls")
async def get_active_calls():
    """List active Conversation Orchestrator conversations with caller profile IDs."""
    if not TWILIO_API_KEY or not TWILIO_API_TOKEN:
        return {"calls": [], "count": 0, "error": "Twilio credentials not configured"}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{MAESTRO_BASE}/Conversations",
                params={"status": "ACTIVE"},
                auth=TWILIO_AUTH,
                timeout=5.0,
            )
            response.raise_for_status()
            data = response.json()

            # Filter to only our Orchestrator config (shared Twilio accounts may have
            # active conversations from other projects)
            conversations = data.get("conversations", [])
            if CONVERSATION_CONFIG_ID:
                conversations = [
                    c for c in conversations if c.get("configurationId") == CONVERSATION_CONFIG_ID
                ]

            calls = []
            for conv in conversations:
                conv_id = conv.get("id", "")

                profile_id = None
                try:
                    p_resp = await client.get(
                        f"{MAESTRO_BASE}/Conversations/{conv_id}/Participants",
                        auth=TWILIO_AUTH,
                        timeout=3.0,
                    )
                    if p_resp.status_code == 200:
                        for p in p_resp.json().get("participants", []):
                            if p.get("type") == "CUSTOMER":
                                profile_id = p.get("profileId")
                                break
                except Exception:
                    pass

                calls.append(
                    {
                        "conversation_id": conv_id,
                        "profile_id": profile_id,
                        "status": conv.get("status", ""),
                        "created_at": conv.get("createdAt", ""),
                    }
                )

            return {"calls": calls, "count": len(calls)}
    except Exception as e:
        logger.error(f"Failed to list active calls: {e}")
        return {"calls": [], "count": 0, "error": str(e)}


@app.get("/dashboard/api/config")
async def get_config():
    """Return dashboard configuration for the frontend."""
    return {
        "project_name": PROJECT_NAME,
        "phone_number": PHONE_NUMBER,
    }


# ---------------------------------------------------------------------------
# AWS Infrastructure API — CloudWatch Logs
# ---------------------------------------------------------------------------


@app.get("/dashboard/api/logs/server")
async def get_server_logs(minutes: int = 5):
    """Fetch TAC server logs from CloudWatch (both CloudFront and Custom Domain stacks).

    Queries all configured log groups and merges results by timestamp.
    Filters out health checks, scanner noise, and stack trace artifacts.
    """
    if not TAC_SERVER_LOG_GROUPS:
        return {"logs": [], "log_group": "", "error": "TAC server log groups not configured"}

    try:
        import asyncio
        import time as _time

        start_time = int((_time.time() - minutes * 60) * 1000)
        all_logs = []
        active_log_group = None

        for log_group in TAC_SERVER_LOG_GROUPS:
            try:
                response = await asyncio.to_thread(
                    logs_client.filter_log_events,
                    logGroupName=log_group,
                    startTime=start_time,
                    limit=200,
                    filterPattern='-"GET /health" -"404 Not Found" -"GET /docs" -"GET /openapi.json" -"GET /redoc" -"Messaging webhook error" -"JSONDecodeError" -"Traceback" -"/usr/local/lib/" -"^^^^" -"~~~~" -"await request." -"json.loads(" -"_default_decoder" -"raw_decode("',
                )

                for event in response.get("events", []):
                    msg = event.get("message", "").strip()
                    if not msg:
                        continue
                    all_logs.append(
                        {
                            "timestamp": event.get("timestamp", 0),
                            "message": msg,
                        }
                    )
                if response.get("events"):
                    active_log_group = log_group
            except logs_client.exceptions.ResourceNotFoundException:
                continue  # Log group doesn't exist for this stack — skip
            except Exception as e:
                logger.warning(f"Failed to fetch logs from {log_group}: {e}")

        # Sort merged results by timestamp
        all_logs.sort(key=lambda x: x["timestamp"])

        display_group = active_log_group or TAC_SERVER_LOG_GROUPS[0]
        return {"logs": all_logs, "log_group": display_group, "count": len(all_logs)}
    except Exception as e:
        logger.warning(f"Failed to fetch server logs: {e}")
        return {"logs": [], "log_group": TAC_SERVER_LOG_GROUPS[0], "error": str(e)}


@app.get("/dashboard/api/logs/agent")
async def get_agent_logs(minutes: int = 5):
    """Fetch Bedrock AgentCore agent logs from CloudWatch.

    Filters out botocore, startup, and instrumentation noise.
    """
    if not AGENT_LOG_GROUP:
        return {"logs": [], "log_group": "", "error": "Agent log group not configured"}

    try:
        import asyncio
        import time as _time

        start_time = int((_time.time() - minutes * 60) * 1000)

        response = await asyncio.to_thread(
            logs_client.filter_log_events,
            logGroupName=AGENT_LOG_GROUP,
            startTime=start_time,
            limit=200,
        )

        logs = []
        # Filter out noisy lines
        skip_prefixes = (
            "{",
            "DEBUG:botocore",
        )
        for event in response.get("events", []):
            msg = event.get("message", "").strip()
            if not msg:
                continue
            # Agent logs can be tab-delimited multi-line — split and filter
            lines = msg.split("\t")
            for line in lines:
                line = line.strip()
                if not line or any(line.startswith(p) for p in skip_prefixes):
                    continue
                logs.append(
                    {
                        "timestamp": event.get("timestamp", 0),
                        "message": line,
                    }
                )

        return {"logs": logs, "log_group": AGENT_LOG_GROUP, "count": len(logs)}
    except Exception as e:
        logger.warning(f"Failed to fetch agent logs: {e}")
        return {"logs": [], "log_group": AGENT_LOG_GROUP, "error": str(e)}


# ---------------------------------------------------------------------------
# Twilio Products API — Memory + Orchestration + Intelligence
# ---------------------------------------------------------------------------


@app.get("/dashboard/api/twilio/{profile_id}")
async def get_twilio_data(profile_id: str):
    """Fetch all Twilio product data for a profile.

    1. Profile traits (Conversation Memory)
    2. Memory recall — observations, summaries
    3. Conversations list (Conversation Orchestrator) — filtered by profileId + configurationId
    4. Participants + messages for the most recent conversation
    5. Conversation Intelligence — operator results for last 2 conversations
    """
    if not TWILIO_API_KEY or not TWILIO_API_TOKEN or not MEMORY_STORE_ID:
        return {"error": "Twilio credentials or Memory Store ID not configured"}

    import re
    if not re.match(r'^[a-zA-Z0-9_-]{1,100}$', profile_id):
        return {"error": "Invalid profile_id format"}

    try:
        async with httpx.AsyncClient() as client:
            # 1. Profile traits
            traits = {}
            try:
                t_resp = await client.get(
                    f"{MEMORY_BASE}/Stores/{MEMORY_STORE_ID}/Profiles/{profile_id}",
                    params={"traitGroups": "Contact,Preferences"},
                    auth=TWILIO_AUTH,
                    timeout=5.0,
                )
                if t_resp.status_code == 200:
                    traits = t_resp.json().get("traits", {})
            except Exception as e:
                logger.warning(f"Failed to fetch profile traits: {e}")

            # 2. Memory recall — observations + summaries
            observations = []
            summaries = []
            try:
                r_resp = await client.post(
                    f"{MEMORY_BASE}/Stores/{MEMORY_STORE_ID}/Profiles/{profile_id}/Recall",
                    auth=TWILIO_AUTH,
                    json={},
                    timeout=10.0,
                )
                if r_resp.status_code == 200:
                    recall = r_resp.json()
                    observations = [
                        {"content": o.get("content", ""), "id": o.get("id", "")}
                        for o in recall.get("observations", [])
                    ]
                    summaries = [
                        {
                            "content": s.get("content", ""),
                            "conversation_id": s.get("conversationId", ""),
                            "id": s.get("id", ""),
                        }
                        for s in recall.get("summaries", [])
                    ]
            except Exception as e:
                logger.warning(f"Failed to recall memory: {e}")

            # 3. Conversations list from Conversation Orchestrator — filtered by profileId, paginated
            #    Then client-side filter by configurationId (shared Twilio accounts)
            all_maestro_convs = []
            try:
                # Single call — no pagination. The Orchestrator profileId filter
                # doesn't reliably filter server-side, and pagination loops
                # infinitely. pageSize=100 captures all recent conversations
                # in one request; we filter by configurationId client-side.
                c_resp = await client.get(
                    f"{MAESTRO_BASE}/Conversations",
                    params={
                        "status": ["CLOSED", "ACTIVE"],
                        "profileId": profile_id,
                        "pageSize": 100,
                    },
                    auth=TWILIO_AUTH,
                    timeout=10.0,
                )
                if c_resp.status_code == 200:
                    all_maestro_convs = c_resp.json().get("conversations", [])
            except Exception as e:
                logger.warning(f"Failed to list conversations: {e}")

            # Filter to our Orchestrator config
            if CONVERSATION_CONFIG_ID:
                our_convs = [
                    c
                    for c in all_maestro_convs
                    if c.get("configurationId") == CONVERSATION_CONFIG_ID
                ]
            else:
                our_convs = all_maestro_convs

            # Build conversation details (sorted most recent first)
            our_convs.sort(key=lambda x: x.get("createdAt", ""), reverse=True)

            # Filter conversations by verifying profile_id in participants.
            # The Orchestrator profileId query param is unreliable server-side,
            # so we check participants for each conversation to confirm ownership.
            conversations = []
            for conv in our_convs[:50]:
                cid = conv.get("id", "")

                # Fetch participants to verify profile ownership + get channel info
                channel = "UNKNOWN"
                participant_count = 0
                participants = []
                try:
                    p_resp = await client.get(
                        f"{MAESTRO_BASE}/Conversations/{cid}/Participants",
                        auth=TWILIO_AUTH,
                        timeout=3.0,
                    )
                    if p_resp.status_code == 200:
                        parts = p_resp.json().get("participants", [])
                        participant_count = len(parts)

                        # Check if requested profile_id is a participant
                        profile_match = any(
                            p.get("profileId") == profile_id for p in parts
                        )
                        if not profile_match:
                            continue  # Skip — belongs to a different profile

                        for p in parts:
                            addr = p.get("addresses", [{}])
                            ch = addr[0].get("channel", "") if addr else ""
                            if ch:
                                channel = ch
                            participants.append(
                                {
                                    "type": p.get("type", ""),
                                    "profile_id": p.get("profileId"),
                                    "address": addr[0].get("address", "") if addr else "",
                                    "channel": ch,
                                }
                            )
                    else:
                        continue  # Can't verify ownership — skip
                except Exception:
                    continue  # Can't verify ownership — skip

                # Count messages (only for first 5 verified conversations)
                message_count = 0
                if len(conversations) < 5:
                    try:
                        m_resp = await client.get(
                            f"{MAESTRO_BASE}/Conversations/{cid}/Communications",
                            auth=TWILIO_AUTH,
                            timeout=3.0,
                        )
                        if m_resp.status_code == 200:
                            message_count = len(m_resp.json().get("communications", []))
                    except Exception:
                        pass

                conversations.append(
                    {
                        "conversation_id": cid,
                        "status": conv.get("status", ""),
                        "created_at": conv.get("createdAt", ""),
                        "channel": channel,
                        "participant_count": participant_count,
                        "participants": participants,
                        "message_count": message_count,
                    }
                )

            # 4. Messages for the most recent conversation
            recent_messages = []
            if conversations:
                most_recent_id = conversations[0]["conversation_id"]
                recent_messages = await _fetch_messages(client, most_recent_id)

            # Determine unique channels
            channels = list(set(c["channel"] for c in conversations if c["channel"] != "UNKNOWN"))

            # 5. Conversation Intelligence — operator results for last 2 conversations
            intelligence_conversations = []
            for conv in conversations[:2]:
                ci = await _fetch_intelligence(
                    client,
                    conv["conversation_id"],
                    CONVERSATION_CONFIG_ID,
                )
                if ci:
                    intelligence_conversations.append(
                        {
                            "conversation_id": conv["conversation_id"],
                            "summary": ci["summary"],
                            "sentiments": ci["sentiments"],
                            "stats": ci["stats"],
                        }
                    )

            return {
                "profile_id": profile_id,
                "memory": {
                    "traits": traits,
                    "observations": observations,
                    "summaries": summaries,
                    "stats": {
                        "observations": len(observations),
                        "summaries": len(summaries),
                    },
                },
                "orchestration": {
                    "conversations": conversations,
                    "recent_messages": recent_messages,
                    "stats": {
                        "conversations": len(conversations),
                        "channels": channels or ["N/A"],
                    },
                },
                "intelligence": {
                    "total_conversations": len(conversations),
                    "conversations": intelligence_conversations,
                },
            }
    except Exception as e:
        logger.error(f"Failed to fetch Twilio data for {profile_id}: {e}")
        return {"error": str(e)}


@app.get("/dashboard/api/twilio/conversation/{conv_id}/messages")
async def get_conversation_messages(conv_id: str):
    """Fetch messages (Communications) for a specific conversation.

    Lazy-loaded when user clicks a conversation row in the Orchestration panel.
    """
    if not TWILIO_API_KEY or not TWILIO_API_TOKEN:
        return {"messages": [], "error": "Twilio credentials not configured"}

    try:
        async with httpx.AsyncClient() as client:
            messages = await _fetch_messages(client, conv_id)
            return {"conversation_id": conv_id, "messages": messages}
    except Exception as e:
        logger.error(f"Failed to fetch messages for {conv_id}: {e}")
        return {"messages": [], "error": str(e)}


async def _fetch_messages(client: httpx.AsyncClient, conv_id: str) -> list[dict]:
    """Fetch and parse Communications for a conversation."""
    try:
        resp = await client.get(
            f"{MAESTRO_BASE}/Conversations/{conv_id}/Communications",
            auth=TWILIO_AUTH,
            timeout=5.0,
        )
        if resp.status_code != 200:
            return []

        messages = []
        for comm in resp.json().get("communications", []):
            author = comm.get("author", {})
            content = comm.get("content", {})
            text = content.get("text", "") if isinstance(content, dict) else ""

            # Determine if AGENT or CUSTOMER based on participant address
            # Agent address is the Twilio phone number, Customer is the caller
            author_address = author.get("address", "")
            author_type = "AGENT" if author_address == PHONE_NUMBER else "CUSTOMER"

            messages.append(
                {
                    "author_type": author_type,
                    "text": text,
                    "address": author_address,
                    "created_at": comm.get("createdAt", ""),
                }
            )

        return messages
    except Exception as e:
        logger.warning(f"Failed to fetch messages for {conv_id}: {e}")
        return []


async def _fetch_intelligence(
    client: httpx.AsyncClient,
    conv_id: str,
    maestro_config_id: str,
) -> dict | None:
    """Fetch Conversation Intelligence results for a conversation.

    Uses GET /v3/OperatorResults?conversationId={conv_id} with pagination
    to get all results. Separates sentiment (COMMUNICATION trigger) from
    summary (CONVERSATION_END trigger).
    """
    try:
        # Paginate through all operator results
        all_items = []
        params: dict[str, Any] = {"conversationId": conv_id, "pageSize": 100}
        while True:
            resp = await client.get(
                "https://intelligence.twilio.com/v3/OperatorResults",
                params=params,
                auth=TWILIO_AUTH,
                timeout=10.0,
            )
            if resp.status_code != 200:
                break
            data = resp.json()
            all_items.extend(data.get("items", []))
            next_token = data.get("meta", {}).get("nextToken")
            if not next_token:
                break
            params["nextToken"] = next_token

        if not all_items:
            return None

        sentiments = []
        summary = None
        counts = {"positive": 0, "neutral": 0, "negative": 0, "mixed": 0}

        for item in all_items:
            trigger = item.get("executionDetails", {}).get("trigger", {}).get("on", "")
            result = item.get("result", {})

            if trigger == "COMMUNICATION":
                label = result.get("label", "neutral")
                sentiments.append(
                    {
                        "label": label,
                        "created_at": item.get("dateCreated", ""),
                    }
                )
                if label in counts:
                    counts[label] += 1

            elif trigger == "CONVERSATION_END":
                summary = result.get("text", "")

        return {
            "summary": summary,
            "sentiments": sentiments,
            "stats": counts,
        }
    except Exception as e:
        logger.warning(f"Failed to fetch intelligence for {conv_id}: {e}")
        return None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clean_dynamo_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert DynamoDB items to plain dicts (handle Decimal, sets, etc.)."""
    import json
    from decimal import Decimal

    class DecimalEncoder(json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, Decimal):
                return float(obj) if obj % 1 else int(obj)
            if isinstance(obj, set):
                return list(obj)
            return super().default(obj)

    return json.loads(json.dumps(items, cls=DecimalEncoder))
