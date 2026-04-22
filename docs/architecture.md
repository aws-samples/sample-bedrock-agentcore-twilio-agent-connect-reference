<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# Architecture

## Overview

```mermaid
graph LR
    classDef twilio fill:#FFF,stroke:#F22F46,stroke-width:2px,color:#121C2D
    classDef aws fill:#FFF,stroke:#FF9900,stroke-width:2px,color:#121C2D
    classDef awsSub fill:#FFF,stroke:#FF9900,stroke-width:1.5px,color:#606B85,stroke-dasharray:4 2
    classDef caller fill:#F5F5F5,stroke:#8891AA,stroke-width:1.5px,color:#121C2D

    Caller((Caller<br/>Voice / SMS)):::caller

    subgraph TwilioRegion[" Twilio "]
        direction TB
        CR[ConversationRelay<br/>STT / TTS]:::twilio
        CO[Conversation Orchestrator]:::twilio
        CM[Conversation Memory]:::twilio
        CI[Conversation Intelligence]:::twilio
    end

    subgraph AWSRegion[" AWS "]
        direction TB

        subgraph Endpoint["Public Endpoint Domain"]
            direction LR
            CFD["Amazon CloudFront<br/>make run-cloudfront"]:::aws
            R53["Amazon Route 53 + ACM<br/>make run-custom-domain"]:::aws
            NGR["ngrok + Local TAC Server<br/>make run-ngrok"]:::aws
        end

        subgraph Server["Amazon ECS on Fargate"]
            direction LR
            ALB[Application Load Balancer]:::aws
            TAC[TAC Server<br/>AWS-TAC Connector]:::aws
        end

        subgraph AC["Amazon Bedrock AgentCore"]
            direction LR
            RT[AgentCore Runtime<br/>support_agent]:::aws
            ACMEM[Bedrock AgentCore Memory<br/>STM / LTM]:::awsSub
            GW[Bedrock AgentCore Gateway<br/>MCP Tools]:::awsSub
        end

        DDB[(Amazon DynamoDB)]:::aws
    end

    Caller -->|Voice / SMS| CR
    CR -.->|WSS| CFD
    CR -.->|WSS| R53
    CR -.->|WSS| NGR
    CFD --> ALB
    R53 --> ALB
    ALB --> TAC
    TAC -.->|"WSS presigned"| RT
    NGR -.->|"WSS presigned"| RT
    TAC -->|HTTPS| CO
    TAC -->|HTTPS| CM
    CO -->|HTTPS| CI
    RT --> ACMEM
    RT -.-> GW
    RT --> DDB

    style TwilioRegion fill:#FEF2F3,stroke:#F22F46,stroke-width:1.5px,color:#F22F46
    style AWSRegion fill:#FFF8F0,stroke:#FF9900,stroke-width:1.5px,color:#FF9900
    style Endpoint fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style Server fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style AC fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
```

**Arrows:** Solid = HTTP/HTTPS | Dotted = WebSocket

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

## Infrastructure View

```mermaid
graph TB
    classDef twilio fill:#FFF,stroke:#F22F46,stroke-width:2px,color:#121C2D
    classDef aws fill:#FFF,stroke:#FF9900,stroke-width:2px,color:#121C2D
    classDef awsInternal fill:#FFF,stroke:#FF9900,stroke-width:1.5px,color:#606B85,stroke-dasharray:4 2
    classDef caller fill:#F5F5F5,stroke:#8891AA,stroke-width:1.5px,color:#121C2D
    classDef storage fill:#FFF,stroke:#FF9900,stroke-width:1.5px,color:#121C2D

    Caller((Caller<br/>Voice / SMS)):::caller

    subgraph TwilioRegion[" Twilio "]
        direction LR
        CR[ConversationRelay<br/>STT / TTS / WebSocket]:::twilio
        CO[Conversation<br/>Orchestrator]:::twilio
        CM[Conversation<br/>Memory]:::twilio
        CI[Conversation<br/>Intelligence]:::twilio
    end

    subgraph AWSRegion[" AWS "]
        CF[Amazon CloudFront<br/>HTTPS / WSS]:::aws
        ALB[Application Load Balancer]:::aws

        subgraph ECSCluster["Amazon ECS on Fargate"]
            direction LR
            TAC[TAC Server<br/>AWS-TAC Connector SDK]:::aws
            DASH[Dashboard]:::aws
        end

        subgraph AgentCoreRegion["Amazon Bedrock AgentCore"]
            direction LR
            RT[Runtime]:::aws
            MVM[microVM<br/>support_agent<br/>Strands + Claude Haiku]:::awsInternal
            ACMEM[AgentCore Memory<br/>STM / LTM]:::aws
            GW[Gateway<br/>MCP Tools]:::awsInternal
        end

        DDB[(Amazon DynamoDB<br/>Reservations / Flights)]:::storage
        S3[(Amazon S3<br/>Access Logs)]:::storage
        CW[Amazon CloudWatch<br/>Logs]:::storage
        ECR[Amazon ECR<br/>Container Images]:::storage
    end

    Caller -->|PSTN / SMS| CR
    CR <-->|WSS| CF
    CF <-->|HTTP:80| ALB
    ALB <-->|:8000| TAC
    ALB -->|:8899| DASH
    TAC <-->|WSS presigned URL| RT
    RT --> MVM
    MVM -->|Tool calls| DDB
    MVM -.->|Gateway tools| GW
    RT --> ACMEM
    TAC <-->|HTTPS| CO
    TAC <-->|HTTPS| CM
    CO --> CI
    ECSCluster --> CW
    ALB --> S3
    CF --> S3
    ECR -.->|Image pull| ECSCluster

    style TwilioRegion fill:#FEF2F3,stroke:#F22F46,stroke-width:1.5px,color:#F22F46
    style AWSRegion fill:#FFF8F0,stroke:#FF9900,stroke-width:1.5px,color:#FF9900
    style ECSCluster fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
    style AgentCoreRegion fill:#FFF5E6,stroke:#FF9900,stroke-width:1px,stroke-dasharray:4 2,color:#FF9900
```

## Call Flow — Voice + SMS with Memory Injection

```mermaid
sequenceDiagram
    box #FEF2F3 Twilio
        participant C as Caller
        participant CR as ConversationRelay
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
    TAC-->>CR: TwiML (ConversationRelay config)
    CR->>TAC: WebSocket /ws (bidirectional)

    TAC->>CO: Create conversation
    CO-->>TAC: conversation_id + profile_id

    TAC->>CM: Get profile traits
    CM-->>TAC: Customer context (observations, summaries)

    Note over TAC,VM: Memory context injected into agent system prompt

    TAC->>AC: WSS presigned URL (session_id = profile_id)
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

    C->>CR: SMS message
    CR->>TAC: Webhook (POST /webhook)

    TAC->>CO: Create conversation
    CO-->>TAC: conversation_id + profile_id

    TAC->>CM: Recall memories
    CM-->>TAC: Memory context

    TAC->>AC: HTTP invoke_agent_runtime
    AC->>VM: {prompt, channel: "sms", memoryContext}
    VM->>DB: Tool calls
    DB-->>VM: Results
    VM-->>TAC: Buffered response
    TAC-->>CR: SMS reply
    CR-->>C: SMS response
```
