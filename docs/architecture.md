<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# Architecture

<!-- Architecture diagram — coming soon -->

## Components

| Component | Description | Provider |
|-----------|-------------|----------|
| TAC (Agent Connect) | Omni-channel SDK — voice, SMS, WhatsApp channel handling | Twilio |
| AWS-TAC Connector SDK | AWS-native TAC connector with Amazon Bedrock AgentCore integration | Twilio + AWS |
| Conversation Orchestrator | Conversation lifecycle management — links Memory + CI | Twilio |
| Conversation Memory | Customer memory — observations and summaries persisted across calls | Twilio |
| Conversation Intelligence | Real-time sentiment analysis, post-call summaries | Twilio |
| ConversationRelay | WebSocket bridge — STT/TTS, voice streaming, interrupt handling | Twilio |
| Amazon Bedrock AgentCore Runtime | Fully managed agent hosting with microVM isolation | AWS |
| Bedrock AgentCore CLI | Project creation, agent deployment, local development | AWS |
| Strands Agents SDK | Python agent framework with tool use and streaming | AWS |
| Amazon DynamoDB | NoSQL database for synthetic demo data | AWS |
