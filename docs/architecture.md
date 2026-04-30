<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# Architecture

## Overview

```mermaid
graph TB
    classDef twilio fill:#FFF,stroke:#F22F46,stroke-width:2px,color:#121C2D,font-size:14px
    classDef aws fill:#FFF,stroke:#FF9900,stroke-width:2px,color:#121C2D,font-size:14px
    classDef awsSub fill:#FFF,stroke:#FF9900,stroke-width:1.5px,color:#606B85,stroke-dasharray:4 2,font-size:14px
    classDef caller fill:#F5F5F5,stroke:#8891AA,stroke-width:1.5px,color:#121C2D,font-size:14px

    Caller((User<br/>Voice / SMS)):::caller

    subgraph TwilioRegion[" Twilio "]
        direction TB
        CR[Conversation Relay<br/>STT / TTS]:::twilio
        subgraph TwilioOrch[" "]
            direction LR
            CO[Conversation Orchestrator]:::twilio
            CI[Conversation Intelligence]:::twilio
        end
        subgraph TwilioMem[" "]
            CM[Conversation Memory]:::twilio
        end
    end

    subgraph AWSRegion[" AWS "]
        direction TB
        subgraph Endpoint["Public Endpoint Domain"]
            direction TB
            subgraph EndpointNodes[" "]
                direction LR
                CFD["Amazon CloudFront<br/>make run-cloudfront"]:::aws
                R53["Amazon Route 53 + ACM<br/>make run-custom-domain"]:::aws
                NGR["ngrok + Local TAC Server<br/>make run-ngrok"]:::aws
            end
            ALB[Application Load Balancer]:::aws
        end

        subgraph ECS["Amazon ECS on Fargate"]
            direction LR
            TAC[TAC Server — ECS Task<br/>AWS-TAC Connector]:::aws
            DASH[Demo Dashboard — ECS Task]:::aws
        end

        subgraph AC["Amazon Bedrock AgentCore"]
            direction LR
            RT[AgentCore Runtime<br/>support_agent]:::aws
            ACMEM[Bedrock AgentCore Memory<br/>STM / LTM]:::awsSub
            GW[Bedrock AgentCore Gateway<br/>MCP Tools]:::awsSub
        end

        LMB[AWS Lambda<br/>Gateway Tool]:::aws
        DDB[(Amazon DynamoDB)]:::aws
    end

    Caller -->|Voice| CR
    Caller -->|SMS| CO
    CR -.->|WSS| CFD
    CR -.->|WSS| R53
    CR -.->|WSS| NGR
    R53 --> ALB
    CFD --> ALB
    NGR --> ALB
    ALB -->|"/twiml, /ws, /webhook"| TAC
    ALB -->|"/dashboard"| DASH
    TAC -.->|"WSS SigV4 /ws"| RT
    TAC -->|"HTTP /invocations"| RT
    TAC -->|"TAC SDK API (HTTPS)"| CO
    TAC -->|"TAC SDK API (HTTPS)"| CM
    CO -->|"HTTPS webhook"| Endpoint
    CO -->|HTTPS| CI
    RT --> ACMEM
    RT --> GW
    RT --> DDB
    GW --> LMB
    LMB --> DDB

    style TwilioRegion fill:#FEF2F3,stroke:#F22F46,stroke-width:1.5px,color:#F22F46,font-weight:bold,font-size:16px
    style TwilioOrch fill:transparent,stroke:none
    style TwilioMem fill:transparent,stroke:none
    style AWSRegion fill:#FFF8F0,stroke:#FF9900,stroke-width:1.5px,color:#FF9900,font-weight:bold,font-size:16px
    style Endpoint fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style EndpointNodes fill:transparent,stroke:none
    style ECS fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style AC fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900

    linkStyle default stroke:#333,stroke-width:2px
```

## Components

| Component | Description | Provider |
|-----------|-------------|----------|
| TAC (Agent Connect) | Omni-channel SDK — voice, SMS, WhatsApp channel handling | Twilio |
| AWS-TAC Connector SDK | AWS-native TAC connector with Amazon Bedrock AgentCore integration | Twilio + AWS |
| Conversation Orchestrator | Conversation lifecycle management — links Memory + CI | Twilio |
| Conversation Memory | Customer memory — observations and summaries persisted across calls | Twilio |
| Conversation Intelligence | Real-time sentiment analysis, post-call summaries | Twilio |
| Conversation Relay | WebSocket bridge — STT/TTS, voice streaming, interrupt handling | Twilio |
| Amazon Bedrock AgentCore Runtime | Fully managed agent hosting with microVM isolation | AWS |
| Bedrock AgentCore CLI | Project creation, agent deployment, local development | AWS |
| Strands Agents SDK | Python agent framework with tool use and streaming | AWS |
| Amazon DynamoDB | NoSQL database for synthetic demo data | AWS |

## Call Flow — Voice + SMS with Memory Injection

```mermaid
sequenceDiagram
    box #FEF2F3 Twilio
        participant C as Caller
        participant CR as Conversation Relay
        participant CO as Conversation<br/>Orchestrator
        participant CM as Conversation<br/>Memory
    end
    box #FFF8F0 AWS
        participant TAC as TAC Server<br/>(ECS)
        participant AC as Bedrock AgentCore<br/>Runtime
        participant VM as microVM<br/>(support_agent)
        participant DB as DynamoDB
    end

    Note over C,DB: Voice Call Flow

    C->>CR: Phone call (PSTN)
    CR->>TAC: POST /twiml
    TAC-->>CR: TwiML (Conversation Relay config)
    CR->>TAC: WebSocket /ws (bidirectional)

    TAC->>CO: Create conversation
    CO-->>TAC: conversation_id + profile_id

    TAC->>CM: Get profile traits
    CM-->>TAC: Customer context (observations, summaries)

    Note over TAC,VM: Memory context injected into agent system prompt

    TAC->>AC: WSS SigV4 (session_id = profile_id)
    AC->>VM: Spawn microVM (Strands + Claude Haiku)

    loop Each voice utterance (streaming)
        CR->>TAC: User speech (STT text)
        TAC->>CM: Recall memories
        CM-->>TAC: Memory context
        TAC->>VM: {voicePrompt, channel: "voice", memoryContext}
        VM->>DB: Tool calls (lookup_reservation, change_seat)
        DB-->>VM: Results
        VM-->>TAC: Token stream
        TAC-->>CR: Token stream
        CR-->>C: Agent speech (TTS)
    end

    Note over C,DB: SMS Flow

    C->>CO: SMS message (via Twilio number)
    CO->>TAC: Webhook (POST /webhook)

    TAC->>CO: Create conversation
    CO-->>TAC: conversation_id + profile_id

    TAC->>CM: Recall memories
    CM-->>TAC: Memory context

    TAC->>AC: HTTP /invocations (session_id = profile_id)
    AC->>VM: {prompt, channel: "sms", memoryContext}
    VM->>DB: Tool calls
    DB-->>VM: Results
    VM-->>TAC: Buffered response
    TAC-->>CO: SMS reply
    CO-->>C: SMS response
```
