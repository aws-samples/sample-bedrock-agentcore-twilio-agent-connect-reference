# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
ConversationRelay configuration for SkyOwl Airlines voice interactions.

These settings are the DESIRED CR config for SkyOwl Airlines. However, the TAC SDK's
generate_twiml() does not currently support passing arbitrary CR attributes — only
url and welcome_greeting are forwarded. These values are kept here for documentation
and future use when the SDK adds support.

See: notes/decisions/cr-config-approach.md

References:
- Twilio ConversationRelay TwiML: https://www.twilio.com/docs/voice/conversationrelay
- TAC VoiceChannel.generate_twiml: twilio-agent-connect-python/src/tac/channels/voice.py
"""

# Welcome greeting — spoken when the caller connects
# Req 15.2 — SkyOwl Airlines persona
WELCOME_GREETING = (
    "Hi, thanks for calling SkyOwl Airlines! I'm SkyOwl, your virtual assistant. "
    "How can I help you today?"
)

# ConversationRelay configuration — Req 14.4
# These are Twilio ConversationRelay TwiML attributes.
# https://www.twilio.com/docs/voice/conversationrelay#conversationrelay-attributes
DEFAULT_CR_CONFIG = {
    "welcome_greeting": WELCOME_GREETING,
    "welcome_greeting_interruptible": "any",
    "tts_provider": "Google",
    "voice": "en-US-Journey-F",
    "transcription_provider": "Deepgram",
    "speech_model": "nova-2-general",
    "interruptible": "any",
    "interrupt_sensitivity": "medium",
    "dtmf_detection": True,
    "hints": "SkyOwl,confirmation code,flight number,seat,refund",
}
