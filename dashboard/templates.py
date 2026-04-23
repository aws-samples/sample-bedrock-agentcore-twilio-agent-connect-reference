# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""
Dashboard HTML template — Twilio-styled single-page app.

Returns complete HTML with embedded CSS and vanilla JS.
No build step, no npm, no external dependencies.
"""

# ---------------------------------------------------------------------------
# Architecture Tab — defined as regular strings (not f-strings) to avoid
# brace escaping in SVG paths, CSS, and JS. Inserted into the template via
# {arch_css}, {arch_html}, {arch_js} variables.
# ---------------------------------------------------------------------------

_ARCH_CSS = """
/* ── Architecture Diagram ────────────────────────────── */
.arch-container { max-width: 1250px; margin: 0 auto; }
.arch-controls {
    display: flex; align-items: center; justify-content: center;
    gap: 12px; margin-bottom: 12px; padding: 10px 16px;
    background: var(--twilio-white); border-radius: 8px;
    border: 1px solid var(--twilio-grey-100);
}
.arch-btn {
    background: var(--twilio-white); border: 1px solid var(--twilio-grey-200);
    border-radius: 6px; padding: 5px 12px; font-size: 12px;
    font-family: var(--font-family); cursor: pointer; color: var(--twilio-navy);
    transition: all 0.15s;
}
.arch-btn:hover { border-color: var(--twilio-red); color: var(--twilio-red); }
.arch-btn.playing { background: var(--twilio-red); color: white; border-color: var(--twilio-red); }
.arch-step-dots { display: flex; gap: 5px; }
.arch-step-dot {
    width: 8px; height: 8px; border-radius: 50%; background: var(--twilio-grey-200);
    cursor: pointer; transition: all 0.2s;
}
.arch-step-dot.active { background: var(--twilio-red); transform: scale(1.3); }
.arch-svg {
    width: 100%; height: auto; border-radius: 12px;
    border: 1px solid var(--twilio-grey-100); background: #FAFAFA;
}
.arch-node rect { rx: 8; ry: 8; }
.arch-node.microvm { opacity: 0.3; transition: opacity 0.5s; }
.arch-node.microvm.lit { opacity: 1; }
.arch-arrow { transition: opacity 0.4s; }
.arch-arrow.dim { opacity: 0.4; }
.arch-arrow.lit { opacity: 1; }
.arch-arrow.dashed { stroke-dasharray: 5 3; }
.arch-arrow-label { transition: opacity 0.3s; font-family: 'Inter', sans-serif; }
.arch-arrow-label.dim { opacity: 0.4; font-size: 7px; }
.arch-arrow-label.lit { opacity: 1; font-weight: 600; font-size: 8px; }
.arch-dot { display: none; }
.arch-dot.flowing { display: block; }
"""

_ARCH_HTML = """
<div class="tab-content" id="tab-arch">
  <div class="arch-container">
    <!-- Controls (top) -->
    <div class="arch-controls">
      <button class="arch-btn" onclick="archPrev()">&#9664; Prev</button>
      <button class="arch-btn playing" id="archPlayBtn" onclick="archTogglePlay()">&#9208; Pause</button>
      <button class="arch-btn" onclick="archNext()">Next &#9654;</button>
      <div class="arch-step-dots" id="archDots"></div>
      <span class="arch-step-label" id="archStepLabel">SkyOwl Airlines &#8212; Voice Call Architecture</span>
    </div>

    <!-- SVG Diagram -->
    <svg viewBox="0 0 1100 440" class="arch-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <marker id="ah-dim" viewBox="0 0 8 6" refX="7" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M0,0 L8,3 L0,6" fill="#D8D8E0"/></marker>
        <marker id="ah-grey" viewBox="0 0 8 6" refX="7" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M0,0 L8,3 L0,6" fill="#8891AA"/></marker>
        <marker id="ah-red" viewBox="0 0 8 6" refX="7" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M0,0 L8,3 L0,6" fill="#F22F46"/></marker>
        <marker id="ah-blue" viewBox="0 0 8 6" refX="7" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M0,0 L8,3 L0,6" fill="#4A90D9"/></marker>
        <marker id="ah-orange" viewBox="0 0 8 6" refX="7" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M0,0 L8,3 L0,6" fill="#FF9900"/></marker>
        <!-- Reverse markers (for marker-start on bidirectional arrows) -->
        <marker id="as-red" viewBox="0 0 8 6" refX="1" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M8,0 L0,3 L8,6" fill="#F22F46"/></marker>
        <marker id="as-blue" viewBox="0 0 8 6" refX="1" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M8,0 L0,3 L8,6" fill="#4A90D9"/></marker>
        <marker id="as-orange" viewBox="0 0 8 6" refX="1" refY="3" markerWidth="7" markerHeight="5" orient="auto"><path d="M8,0 L0,3 L8,6" fill="#FF9900"/></marker>
      </defs>

      <!-- ═══ ZONE BACKGROUNDS (no overlap) ═══ -->
      <!-- Twilio zone: x=130 to x=445 -->
      <rect x="130" y="10" width="315" height="420" rx="12" fill="rgba(242,47,70,0.025)" stroke="#F22F46" stroke-opacity="0.15" stroke-width="1"/>
      <svg x="140" y="16" width="14" height="14" viewBox="0 0 20 20"><path fill="#F22F46" d="M10 0C4.477 0 0 4.477 0 10s4.477 10 10 10 10-4.477 10-10A10 10 0 0010 0zm0 17.333a7.333 7.333 0 110-14.666 7.333 7.333 0 010 14.666zm4.533-9.8a2.067 2.067 0 11-2.066-2.066 2.08 2.08 0 012.066 2.066zm0 4.934a2.067 2.067 0 11-2.066-2.067 2.08 2.08 0 012.066 2.067zm-4.933 0A2.067 2.067 0 117.533 10.4 2.08 2.08 0 019.6 12.467zm0-4.934a2.067 2.067 0 11-2.067-2.066A2.08 2.08 0 019.6 7.533z"/></svg>
      <text x="158" y="27" font-size="10" fill="#F22F46" font-weight="600" font-family="Inter,sans-serif">Twilio</text>

      <!-- AWS zone: x=455 to x=1080 -->
      <rect x="455" y="10" width="625" height="420" rx="12" fill="rgba(255,153,0,0.025)" stroke="#FF9900" stroke-opacity="0.15" stroke-width="1"/>
      <text x="472" y="27" font-size="10" fill="#FF9900" font-weight="600" font-family="Inter,sans-serif">AWS</text>

      <!-- ═══ ROW 1 — MAIN FLOW (y=60, h=65) ═══ -->

      <!-- Caller -->
      <g class="arch-node" id="node-caller">
        <rect x="25" y="58" width="75" height="75" fill="white" stroke="#CACDD8" stroke-width="1.5"/>
        <svg x="33" y="65" width="40" height="40" viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path fill="#606B85" d="M9 15.5a1 1 0 102 0 1 1 0 00-2 0z"/>
          <path fill="#606B85" fill-rule="evenodd" d="M5 4.5A2.5 2.5 0 017.5 2h5A2.5 2.5 0 0115 4.5v11a2.5 2.5 0 01-2.5 2.5h-5A2.5 2.5 0 015 15.5v-11zm9 0V13H6V4.5A1.5 1.5 0 017.5 3h5A1.5 1.5 0 0114 4.5zm0 9.5H6v1.5A1.5 1.5 0 007.5 17h5a1.5 1.5 0 001.5-1.5V14z"/>
        </svg>
        <text x="62" y="120" text-anchor="middle" font-size="8" fill="#8891AA" font-family="Inter,sans-serif">Caller</text>
      </g>

      <!-- Conversation Relay -->
      <g class="arch-node" id="node-cr">
        <rect x="150" y="62" width="140" height="65" fill="white" stroke="#F22F46" stroke-width="1.5"/>
        <svg x="158" y="69" width="12" height="12" viewBox="0 0 20 20"><path fill="#F22F46" d="M10 0C4.477 0 0 4.477 0 10s4.477 10 10 10 10-4.477 10-10A10 10 0 0010 0zm0 17.333a7.333 7.333 0 110-14.666 7.333 7.333 0 010 14.666zm4.533-9.8a2.067 2.067 0 11-2.066-2.066 2.08 2.08 0 012.066 2.066zm0 4.934a2.067 2.067 0 11-2.066-2.067 2.08 2.08 0 012.066 2.067zm-4.933 0A2.067 2.067 0 117.533 10.4 2.08 2.08 0 019.6 12.467zm0-4.934a2.067 2.067 0 11-2.067-2.066A2.08 2.08 0 019.6 7.533z"/></svg>
        <text x="220" y="90" text-anchor="middle" font-size="10" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Conversation Relay</text>
        <text x="220" y="115" text-anchor="middle" font-size="7" fill="#8891AA" font-family="Inter,sans-serif">ConversationRelay</text>
      </g>

      <!-- ECS Fargate (with Twilio icon) -->
      <g class="arch-node" id="node-ecs">
        <rect x="470" y="62" width="140" height="65" fill="white" stroke="#FF9900" stroke-width="1.5"/>
        <image href="https://icon.icepanel.io/AWS/svg/Containers/Elastic-Container-Service.svg" x="478" y="69" width="14" height="14"/>
        <text x="540" y="88" text-anchor="middle" font-size="10" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Amazon ECS</text>
        <svg x="510" y="100" width="9" height="9" viewBox="0 0 20 20"><path fill="#F22F46" d="M10 0C4.477 0 0 4.477 0 10s4.477 10 10 10 10-4.477 10-10A10 10 0 0010 0zm0 17.333a7.333 7.333 0 110-14.666 7.333 7.333 0 010 14.666zm4.533-9.8a2.067 2.067 0 11-2.066-2.066 2.08 2.08 0 012.066 2.066zm0 4.934a2.067 2.067 0 11-2.066-2.067 2.08 2.08 0 012.066 2.067zm-4.933 0A2.067 2.067 0 117.533 10.4 2.08 2.08 0 019.6 12.467zm0-4.934a2.067 2.067 0 11-2.067-2.066A2.08 2.08 0 019.6 7.533z"/></svg>
        <text x="550" y="109" text-anchor="middle" font-size="7" fill="#F22F46" font-family="Inter,sans-serif">Twilio TAC SDK</text>
      </g>

      <!-- Bedrock AgentCore -->
      <g class="arch-node" id="node-agentcore">
        <rect x="690" y="62" width="140" height="65" fill="white" stroke="#FF9900" stroke-width="1.5"/>
        <image href="https://raw.githubusercontent.com/mauliksoni/aws-agentcore-icons/main/agentcore.svg" x="698" y="69" width="14" height="14"/>
        <text x="760" y="88" text-anchor="middle" font-size="10" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Amazon Bedrock AgentCore</text>
        <text x="760" y="115" text-anchor="middle" font-size="7" fill="#8891AA" font-family="Inter,sans-serif">Gateway</text>
      </g>

      <!-- microVM (starts dimmed) -->
      <g class="arch-node microvm" id="node-microvm">
        <rect x="910" y="62" width="140" height="65" fill="white" stroke="#FF9900" stroke-width="1.5" stroke-dasharray="4 2"/>
        <text x="980" y="85" text-anchor="middle" font-size="10" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">microVM</text>
        <text x="980" y="100" text-anchor="middle" font-size="8" fill="#606B85" font-family="Inter,sans-serif">support_agent</text>
        <text x="980" y="118" text-anchor="middle" font-size="6.5" fill="#8891AA" font-family="Inter,sans-serif">Strands + Claude</text>
      </g>

      <!-- ═══ ROW 2 — BRANCHES (y=220, h=65) ═══ -->

      <!-- Conversation Orchestrator -->
      <g class="arch-node" id="node-co">
        <rect x="150" y="220" width="140" height="65" fill="white" stroke="#F22F46" stroke-width="1.5"/>
        <svg x="158" y="228" width="10" height="10" viewBox="0 0 20 20"><path fill="#F22F46" d="M10 0C4.477 0 0 4.477 0 10s4.477 10 10 10 10-4.477 10-10A10 10 0 0010 0zm0 17.333a7.333 7.333 0 110-14.666 7.333 7.333 0 010 14.666zm4.533-9.8a2.067 2.067 0 11-2.066-2.066 2.08 2.08 0 012.066 2.066zm0 4.934a2.067 2.067 0 11-2.066-2.067 2.08 2.08 0 012.066 2.067zm-4.933 0A2.067 2.067 0 117.533 10.4 2.08 2.08 0 019.6 12.467zm0-4.934a2.067 2.067 0 11-2.067-2.066A2.08 2.08 0 019.6 7.533z"/></svg>
        <text x="220" y="250" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Conversation</text>
        <text x="220" y="263" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Orchestrator</text>
        <text x="220" y="278" text-anchor="middle" font-size="6.5" fill="#8891AA" font-family="Inter,sans-serif">(Orchestrator)</text>
      </g>

      <!-- Conversation Memory -->
      <g class="arch-node" id="node-memora">
        <rect x="300" y="220" width="140" height="65" fill="white" stroke="#F22F46" stroke-width="1.5"/>
        <svg x="308" y="228" width="10" height="10" viewBox="0 0 20 20"><path fill="#F22F46" d="M10 0C4.477 0 0 4.477 0 10s4.477 10 10 10 10-4.477 10-10A10 10 0 0010 0zm0 17.333a7.333 7.333 0 110-14.666 7.333 7.333 0 010 14.666zm4.533-9.8a2.067 2.067 0 11-2.066-2.066 2.08 2.08 0 012.066 2.066zm0 4.934a2.067 2.067 0 11-2.066-2.067 2.08 2.08 0 012.066 2.067zm-4.933 0A2.067 2.067 0 117.533 10.4 2.08 2.08 0 019.6 12.467zm0-4.934a2.067 2.067 0 11-2.067-2.066A2.08 2.08 0 019.6 7.533z"/></svg>
        <text x="370" y="250" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Conversation</text>
        <text x="370" y="263" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Memory</text>
        <text x="370" y="278" text-anchor="middle" font-size="6.5" fill="#8891AA" font-family="Inter,sans-serif">(Memory)</text>
      </g>

      <!-- Bedrock AgentCore Memory -->
      <g class="arch-node" id="node-acmemory">
        <rect x="690" y="220" width="140" height="65" fill="white" stroke="#FF9900" stroke-width="1.5"/>
        <image href="https://raw.githubusercontent.com/mauliksoni/aws-agentcore-icons/main/agentcore.svg" x="698" y="228" width="12" height="12"/>
        <text x="760" y="250" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Bedrock AgentCore Memory</text>
        <text x="760" y="278" text-anchor="middle" font-size="6.5" fill="#8891AA" font-family="Inter,sans-serif">(STM / LTM)</text>
      </g>

      <!-- DynamoDB (under microVM) -->
      <g class="arch-node" id="node-dynamo">
        <rect x="910" y="220" width="140" height="65" fill="white" stroke="#FF9900" stroke-width="1.5"/>
        <image href="https://icon.icepanel.io/AWS/svg/Database/DynamoDB.svg" x="918" y="228" width="12" height="12"/>
        <text x="980" y="250" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Amazon DynamoDB</text>
        <text x="980" y="278" text-anchor="middle" font-size="6.5" fill="#8891AA" font-family="Inter,sans-serif">(Tool Calls)</text>
      </g>

      <!-- ═══ ROW 3 — CI (y=340, h=65) ═══ -->

      <!-- Conversation Intelligence -->
      <g class="arch-node" id="node-ci">
        <rect x="150" y="340" width="140" height="65" fill="white" stroke="#F22F46" stroke-width="1.5"/>
        <svg x="158" y="348" width="10" height="10" viewBox="0 0 20 20"><path fill="#F22F46" d="M10 0C4.477 0 0 4.477 0 10s4.477 10 10 10 10-4.477 10-10A10 10 0 0010 0zm0 17.333a7.333 7.333 0 110-14.666 7.333 7.333 0 010 14.666zm4.533-9.8a2.067 2.067 0 11-2.066-2.066 2.08 2.08 0 012.066 2.066zm0 4.934a2.067 2.067 0 11-2.066-2.067 2.08 2.08 0 012.066 2.067zm-4.933 0A2.067 2.067 0 117.533 10.4 2.08 2.08 0 019.6 12.467zm0-4.934a2.067 2.067 0 11-2.067-2.066A2.08 2.08 0 019.6 7.533z"/></svg>
        <text x="220" y="371" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Conversation</text>
        <text x="220" y="384" text-anchor="middle" font-size="9" font-weight="600" fill="#121C2D" font-family="Inter,sans-serif">Intelligence</text>
        <text x="220" y="398" text-anchor="middle" font-size="6.5" fill="#8891AA" font-family="Inter,sans-serif">(Sentiment + Summary)</text>
      </g>

      <!-- ═══ ALL ARROWS (start dim, light up per step) ═══ -->

      <!-- Row 1: Caller → CR -->
      <line class="arch-arrow dim" id="arr-caller-cr" x1="100" y1="95" x2="148" y2="95" stroke="#8891AA" stroke-width="2" marker-end="url(#ah-grey)"/>
      <text class="arch-arrow-label dim" id="lbl-caller-cr" x="124" y="88" text-anchor="middle" font-size="6.5" fill="#8891AA">Voice PSTN</text>

      <!-- Row 1: CR ↔ ECS (single bidirectional arrow) -->
      <line class="arch-arrow dim" id="arr-cr-ecs-fwd" x1="290" y1="95" x2="468" y2="95" stroke="#4A90D9" stroke-width="2" marker-start="url(#as-blue)" marker-end="url(#ah-blue)"/>
      <text class="arch-arrow-label dim" id="lbl-cr-ecs-fwd" x="379" y="87" text-anchor="middle" font-size="6.5" fill="#4A90D9">POST /twiml &#x2192; WSS /ws</text>
      <text class="arch-arrow-label dim" id="lbl-ecs-cr-ret" x="379" y="107" text-anchor="middle" font-size="6.5" fill="#4A90D9">TwiML &#x2190; Token stream</text>

      <!-- Row 1: ECS ↔ Bedrock AgentCore (single bidirectional arrow) -->
      <line class="arch-arrow dim" id="arr-ecs-ac-fwd" x1="610" y1="95" x2="688" y2="95" stroke="#FF9900" stroke-width="2" marker-start="url(#as-orange)" marker-end="url(#ah-orange)"/>
      <text class="arch-arrow-label dim" id="lbl-ecs-ac-fwd" x="649" y="87" text-anchor="middle" font-size="6.5" fill="#FF9900">WSS presigned</text>
      <text class="arch-arrow-label dim" id="lbl-ac-ecs-ret" x="649" y="107" text-anchor="middle" font-size="6.5" fill="#FF9900">Token stream</text>

      <!-- Row 1: Bedrock AgentCore → microVM -->
      <line class="arch-arrow dim" id="arr-ac-vm" x1="830" y1="95" x2="908" y2="95" stroke="#FF9900" stroke-width="2" marker-end="url(#ah-orange)"/>
      <text class="arch-arrow-label dim" id="lbl-ac-vm" x="869" y="77" text-anchor="middle" font-size="6" fill="#FF9900">New microVM each</text>
      <text class="arch-arrow-label dim" id="lbl-ac-vm2" x="869" y="85" text-anchor="middle" font-size="6" fill="#FF9900">session_id (profile_id)</text>

      <!-- Row 1→2: ECS ↔ CO (single bidirectional diagonal) -->
      <line class="arch-arrow dim" id="arr-ecs-co-fwd" x1="480" y1="127" x2="280" y2="218" stroke="#F22F46" stroke-width="2" marker-start="url(#as-red)" marker-end="url(#ah-red)"/>
      <text class="arch-arrow-label dim" id="lbl-ecs-co-fwd" x="350" y="155" text-anchor="middle" font-size="6.5" fill="#F22F46">HTTPS: create conv</text>
      <text class="arch-arrow-label dim" id="lbl-co-ecs-ret" x="370" y="168" text-anchor="middle" font-size="6.5" fill="#F22F46">profile_id + conv_id</text>

      <!-- Row 1→2: ECS ↔ CM (single bidirectional diagonal) -->
      <line class="arch-arrow dim" id="arr-ecs-cm-fwd" x1="540" y1="127" x2="410" y2="218" stroke="#F22F46" stroke-width="2" marker-start="url(#as-red)" marker-end="url(#ah-red)"/>
      <text class="arch-arrow-label dim" id="lbl-ecs-cm-fwd" x="505" y="185" text-anchor="middle" font-size="6.5" fill="#F22F46">HTTPS: Recall</text>
      <text class="arch-arrow-label dim" id="lbl-cm-ecs-ret" x="490" y="198" text-anchor="middle" font-size="6.5" fill="#F22F46">memory_response</text>

      <!-- Row 1→2: microVM → Bedrock AgentCore Memory (diagonal down-left) -->
      <line class="arch-arrow dim" id="arr-vm-mem" x1="950" y1="127" x2="790" y2="218" stroke="#FF9900" stroke-width="2" marker-end="url(#ah-orange)"/>
      <text class="arch-arrow-label dim" id="lbl-vm-mem" x="885" y="168" text-anchor="middle" font-size="6.5" fill="#FF9900">Session load</text>

      <!-- Row 1→2: microVM → DynamoDB (straight down) -->
      <line class="arch-arrow dim" id="arr-vm-ddb" x1="980" y1="127" x2="980" y2="218" stroke="#FF9900" stroke-width="2" marker-end="url(#ah-orange)"/>
      <text class="arch-arrow-label dim" id="lbl-vm-ddb" x="1000" y="175" text-anchor="start" font-size="6.5" fill="#FF9900">Tool calls</text>

      <!-- Row 2→3: CO → CI (down) -->
      <line class="arch-arrow dim" id="arr-co-ci" x1="220" y1="285" x2="220" y2="338" stroke="#F22F46" stroke-width="2" marker-end="url(#ah-red)"/>
      <text class="arch-arrow-label dim" id="lbl-co-ci" x="205" y="318" text-anchor="end" font-size="6.5" fill="#F22F46">Post-call</text>

      <!-- Row 2: CO → CM (internal, dashed, horizontal) -->
      <line class="arch-arrow dim dashed" id="arr-co-cm" x1="290" y1="252" x2="298" y2="252" stroke="#F22F46" stroke-width="1.5" marker-end="url(#ah-red)"/>
      <text class="arch-arrow-label dim" id="lbl-co-cm" x="295" y="243" text-anchor="middle" font-size="5.5" fill="#F22F46">Post-call:</text>
      <text class="arch-arrow-label dim" id="lbl-co-cm2" x="295" y="265" text-anchor="middle" font-size="5.5" fill="#F22F46">memory extract</text>

      <!-- ═══ DATA FLOW DOTS ═══ -->
      <circle class="arch-dot" id="dot-fwd1" r="3.5" fill="#4A90D9"><animateMotion dur="1.2s" repeatCount="indefinite" path="M290,92 L468,92"/></circle>
      <circle class="arch-dot" id="dot-fwd2" r="3.5" fill="#4A90D9"><animateMotion dur="1.2s" repeatCount="indefinite" path="M290,92 L468,92" begin="0.4s"/></circle>
      <circle class="arch-dot" id="dot-fwd3" r="3.5" fill="#FF9900"><animateMotion dur="0.6s" repeatCount="indefinite" path="M610,92 L688,92"/></circle>
      <circle class="arch-dot" id="dot-ret1" r="3.5" fill="#0A7B3E"><animateMotion dur="0.8s" repeatCount="indefinite" path="M688,98 L610,98"/></circle>
      <circle class="arch-dot" id="dot-ret2" r="3.5" fill="#0A7B3E"><animateMotion dur="0.8s" repeatCount="indefinite" path="M688,98 L610,98" begin="0.27s"/></circle>
      <circle class="arch-dot" id="dot-ret3" r="3.5" fill="#0A7B3E"><animateMotion dur="1.2s" repeatCount="indefinite" path="M468,98 L290,98"/></circle>
      <circle class="arch-dot" id="dot-ret4" r="3.5" fill="#0A7B3E"><animateMotion dur="1.2s" repeatCount="indefinite" path="M468,98 L290,98" begin="0.4s"/></circle>

      <!-- Step label moved to controls bar above -->
    </svg>
  </div>
</div>
"""

_ARCH_JS = """
// ── Architecture Animation ────────────────────────────────
var ARROW_COLORS = {
    'caller-cr': '#8891AA',
    'cr-ecs-fwd': '#4A90D9', 'ecs-cr-ret': '#4A90D9',
    'ecs-ac-fwd': '#FF9900', 'ac-ecs-ret': '#FF9900',
    'ac-vm': '#FF9900',
    'ecs-co-fwd': '#F22F46', 'co-ecs-ret': '#F22F46',
    'ecs-cm-fwd': '#F22F46', 'cm-ecs-ret': '#F22F46',
    'co-ci': '#F22F46', 'co-cm': '#F22F46',
    'vm-mem': '#FF9900', 'vm-ddb': '#FF9900',
};
var ARROW_MARKERS = {
    'caller-cr': 'ah-grey',
    'cr-ecs-fwd': 'ah-blue', 'ecs-cr-ret': 'ah-blue',
    'ecs-ac-fwd': 'ah-orange', 'ac-ecs-ret': 'ah-orange',
    'ac-vm': 'ah-orange',
    'ecs-co-fwd': 'ah-red', 'co-ecs-ret': 'ah-red',
    'ecs-cm-fwd': 'ah-red', 'cm-ecs-ret': 'ah-red',
    'co-ci': 'ah-red', 'co-cm': 'ah-red',
    'vm-mem': 'ah-orange', 'vm-ddb': 'ah-orange',
};
// Labels that have a second line (id + "2")
var DUAL_LABELS = ['ac-vm', 'co-cm'];

var ARCH_STEPS = [
    { label: "SkyOwl Airlines \\u2014 Voice Call Architecture", arrows: [], dots: [], microvm: false },
    { label: "1. Caller dials Twilio phone number", arrows: ["caller-cr"], dots: [], microvm: false },
    { label: "2. ConversationRelay: POST /twiml \\u2192 TwiML \\u2192 WSS /ws", arrows: ["caller-cr","cr-ecs-fwd","ecs-cr-ret"], dots: [], microvm: false },
    { label: "3. TAC Server creates conversation via Orchestrator", arrows: ["caller-cr","cr-ecs-fwd","ecs-cr-ret","ecs-co-fwd","co-ecs-ret"], dots: [], microvm: false },
    { label: "4. TAC Server recalls memory \\u2014 observations + summaries", arrows: ["caller-cr","cr-ecs-fwd","ecs-cr-ret","ecs-cm-fwd","cm-ecs-ret"], dots: [], microvm: false },
    { label: "5. TAC Server connects to Bedrock AgentCore \\u2192 new microVM created", arrows: ["caller-cr","cr-ecs-fwd","ecs-cr-ret","ecs-ac-fwd","ac-ecs-ret","ac-vm"], dots: [], microvm: true },
    { label: "6. Agent loads session memory (STM/LTM)", arrows: ["caller-cr","cr-ecs-fwd","ecs-cr-ret","ecs-ac-fwd","ac-ecs-ret","ac-vm","vm-mem"], dots: [], microvm: true },
    { label: "7. User speaks \\u2192 transcribed \\u2192 streamed to agent", arrows: ["caller-cr","cr-ecs-fwd","ecs-ac-fwd","ac-vm"], dots: ["fwd1","fwd2","fwd3"], microvm: true },
    { label: "8. Agent tool call: lookup_reservation \\u2192 DynamoDB", arrows: ["caller-cr","cr-ecs-fwd","ecs-cr-ret","ecs-ac-fwd","ac-ecs-ret","ac-vm","vm-ddb"], dots: [], microvm: true },
    { label: "9. Response streams back \\u2014 token by token \\u2192 TTS \\u2192 caller", arrows: ["caller-cr","ecs-cr-ret","ac-ecs-ret","ac-vm"], dots: ["ret1","ret2","ret3","ret4"], microvm: true },
    { label: "10. Post-call: Orchestrator triggers Intelligence + Memory extraction", arrows: ["ecs-co-fwd","co-ci","co-cm"], dots: [], microvm: false },
];

var ALL_ARROWS = Object.keys(ARROW_COLORS);
var ALL_DOTS = ["fwd1","fwd2","fwd3","ret1","ret2","ret3","ret4"];
var archStep = 0, archPlaying = true, archInterval = null;

function archInit() {
    var dotsEl = document.getElementById('archDots');
    if (!dotsEl) return;
    dotsEl.innerHTML = '';
    for (var i = 0; i < ARCH_STEPS.length; i++) {
        var dot = document.createElement('div');
        dot.className = 'arch-step-dot' + (i === 0 ? ' active' : '');
        dot.setAttribute('data-step', i);
        dot.onclick = function() { archGoTo(parseInt(this.getAttribute('data-step'))); };
        dotsEl.appendChild(dot);
    }
    archRender();
    archInterval = setInterval(archAdvance, 3000);
}

function archRender() {
    var step = ARCH_STEPS[archStep];
    if (!step) return;

    // Update step label
    var stepLabel = document.getElementById('archStepLabel');
    if (stepLabel) stepLabel.textContent = step.label;

    document.querySelectorAll('.arch-step-dot').forEach(function(d, i) {
        d.className = 'arch-step-dot' + (i === archStep ? ' active' : '');
    });

    // Arrows: toggle opacity only (colors stay, just dim vs lit)
    ALL_ARROWS.forEach(function(id) {
        var line = document.getElementById('arr-' + id);
        var lbl = document.getElementById('lbl-' + id);
        var lbl2 = document.getElementById('lbl-' + id + '2');
        var isActive = step.arrows.indexOf(id) >= 0;
        var op = isActive ? '1' : '0.4';
        if (line) line.style.opacity = op;
        if (lbl) { lbl.style.opacity = op; lbl.className.baseVal = isActive ? 'arch-arrow-label lit' : 'arch-arrow-label dim'; }
        if (lbl2) { lbl2.style.opacity = op; lbl2.className.baseVal = isActive ? 'arch-arrow-label lit' : 'arch-arrow-label dim'; }
    });

    ALL_DOTS.forEach(function(id) {
        var el = document.getElementById('dot-' + id);
        if (el) el.style.display = step.dots.indexOf(id) >= 0 ? 'block' : 'none';
    });

    var vm = document.getElementById('node-microvm');
    if (vm) vm.className.baseVal = step.microvm ? 'arch-node microvm lit' : 'arch-node microvm';
}

function archAdvance() { archStep = (archStep + 1) % ARCH_STEPS.length; archRender(); }
function archNext() { archStep = (archStep + 1) % ARCH_STEPS.length; archRender(); }
function archPrev() { archStep = (archStep - 1 + ARCH_STEPS.length) % ARCH_STEPS.length; archRender(); }
function archGoTo(n) { archStep = n; archRender(); }
function archTogglePlay() {
    archPlaying = !archPlaying;
    var btn = document.getElementById('archPlayBtn');
    if (archPlaying) {
        archInterval = setInterval(archAdvance, 3000);
        if (btn) { btn.innerHTML = '&#9208; Pause'; btn.classList.add('playing'); }
    } else {
        clearInterval(archInterval);
        if (btn) { btn.innerHTML = '&#9654; Play'; btn.classList.remove('playing'); }
    }
}
"""


def get_dashboard_html(config: dict) -> str:
    """Generate the dashboard HTML page.

    Args:
        config: Dict with project_name, phone_number, reservations_table, flights_table.
    """
    phone = config.get("phone_number", "N/A")
    project = config.get("project_name", "SkyOwl")
    res_table = config.get("reservations_table", "Reservations")
    flights_table = config.get("flights_table", "Flights")

    # Architecture tab content — regular strings inserted into f-string
    arch_css = _ARCH_CSS
    arch_html = _ARCH_HTML
    arch_js = _ARCH_JS

    # Security: B608 false positive — this is an HTML template, not a SQL query.
    # No database operations in this function. XSS mitigated via escapeHtml() in JS.
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SkyOwl Airlines Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
@font-face {{
    font-family: 'Twilio Sans Display';
    font-weight: 800;
    font-style: normal;
    src: url('https://assets.swoogo.com/custom-font/7071.ttf') format('truetype');
}}
:root {{
    --twilio-red: #F22F46;
    --twilio-red-dark: #D91C34;
    --twilio-navy: #121C2D;
    --twilio-navy-light: #1A2744;
    --twilio-dark: #0D122B;
    --twilio-grey-50: #F4F4F6;
    --twilio-grey-100: #E8E8ED;
    --twilio-grey-200: #CACDD8;
    --twilio-grey-400: #8891AA;
    --twilio-grey-600: #606B85;
    --twilio-white: #FFFFFF;
    --font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    --font-mono: 'SF Mono', 'Fira Code', 'Fira Mono', monospace;
}}

* {{ margin: 0; padding: 0; box-sizing: border-box; }}

body {{
    font-family: var(--font-family);
    background: var(--twilio-grey-50);
    color: var(--twilio-navy);
    min-height: 100vh;
}}

/* ── Top Bar ─────────────────────────────────────────── */
.topbar {{
    background: var(--twilio-navy);
    color: var(--twilio-white);
    padding: 14px 24px;
}}

.topbar-main {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    position: relative;
    margin-bottom: 2px;
}}

.topbar-left h1 {{
    font-size: 20px;
    font-weight: 700;
}}

.topbar-center {{
    position: absolute;
    left: 50%;
    transform: translateX(-50%);
    font-family: 'Twilio Sans Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    font-size: 20px;
    font-weight: 800;
    letter-spacing: 2px;
    text-transform: uppercase;
    color: var(--twilio-red);
}}

.topbar-right {{
    display: flex;
    align-items: center;
    gap: 12px;
}}

.github-btn {{
    background: rgba(255,255,255,0.1);
    color: var(--twilio-white);
    padding: 6px 14px;
    border-radius: 4px;
    font-size: 12px;
    font-weight: 500;
    text-decoration: none;
    border: 1px solid rgba(255,255,255,0.2);
    transition: background 0.15s;
}}

.github-btn:hover {{
    background: rgba(255,255,255,0.2);
}}

.topbar .subtitle {{
    font-size: 12px;
    color: var(--twilio-grey-400);
    font-weight: 400;
}}

/* ── Active Calls Banner ─────────────────────────────── */
.active-calls {{
    background: var(--twilio-navy-light);
    color: var(--twilio-white);
    padding: 10px 24px;
    font-size: 13px;
    display: flex;
    align-items: center;
    border-bottom: 1px solid rgba(255,255,255,0.06);
}}

.active-calls-left {{
    display: flex;
    align-items: center;
    gap: 8px;
}}

.active-calls .dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    display: inline-block;
}}

.dot-active {{
    background: var(--twilio-red);
    animation: pulse 1.5s infinite;
}}

.dot-idle {{
    background: var(--twilio-grey-400);
}}

@keyframes pulse {{
    0%, 100% {{ opacity: 1; }}
    50% {{ opacity: 0.4; }}
}}

.active-calls .call-details {{
    color: var(--twilio-grey-200);
    font-family: var(--font-mono);
    font-size: 12px;
}}

.copy-btn {{
    background: transparent;
    border: none;
    color: var(--twilio-grey-400);
    cursor: pointer;
    font-size: 11px;
    padding: 0 3px;
    transition: color 0.15s;
}}

.copy-btn:hover {{
    color: var(--twilio-white);
}}

.copy-btn.copied {{
    color: #0A7B3E;
}}

/* ── Tabs ─────────────────────────────────────────────── */
.tab-bar {{
    background: var(--twilio-white);
    border-bottom: 1px solid var(--twilio-grey-100);
    padding: 0 24px;
    display: flex;
    gap: 0;
}}

.tab {{
    padding: 12px 20px;
    font-size: 13px;
    font-weight: 500;
    color: var(--twilio-grey-600);
    cursor: pointer;
    border-bottom: 2px solid transparent;
    transition: all 0.15s;
    user-select: none;
}}

.tab:hover {{
    color: var(--twilio-navy);
}}

.tab.active {{
    color: var(--twilio-red);
    border-bottom-color: var(--twilio-red);
}}

.tab-content {{
    display: none;
    padding: 24px;
    max-width: 1400px;
}}

.tab-content.active {{
    display: block;
}}

/* ── Cards ────────────────────────────────────────────── */
.card {{
    background: var(--twilio-white);
    border-radius: 8px;
    border: 1px solid var(--twilio-grey-100);
    overflow: hidden;
}}

.card-header {{
    padding: 14px 20px;
    font-size: 14px;
    font-weight: 600;
    border-bottom: 1px solid var(--twilio-grey-100);
    background: var(--twilio-grey-50);
    display: flex;
    justify-content: space-between;
    align-items: center;
}}

.card-body {{
    padding: 16px 20px;
}}

.refresh-btn {{
    background: transparent;
    color: var(--twilio-red);
    border: 1px solid var(--twilio-red);
    padding: 4px 10px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
    font-family: var(--font-family);
    cursor: pointer;
    transition: all 0.15s;
    display: flex;
    align-items: center;
    gap: 4px;
}}

.refresh-btn:hover {{
    background: var(--twilio-red);
    color: var(--twilio-white);
}}

.refresh-btn:active {{
    transform: scale(0.95);
}}

/* ── Tables Grid ──────────────────────────────────────── */
.tables-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
    margin-bottom: 20px;
}}

@media (max-width: 900px) {{
    .tables-grid {{
        grid-template-columns: 1fr;
    }}
}}

/* ── Reference Card ───────────────────────────────────── */
.ref-card {{
    background: linear-gradient(135deg, var(--twilio-navy), var(--twilio-navy-light));
    color: var(--twilio-white);
    border-radius: 8px;
    padding: 20px 24px;
    margin-bottom: 20px;
}}

.ref-card h3 {{
    font-size: 15px;
    font-weight: 600;
    margin-bottom: 12px;
    color: var(--twilio-grey-100);
}}

.ref-card .demo-step {{
    display: flex;
    align-items: flex-start;
    gap: 10px;
    margin-bottom: 8px;
    font-size: 13px;
    line-height: 1.5;
}}

.ref-card .step-num {{
    background: var(--twilio-red);
    color: var(--twilio-white);
    min-width: 22px;
    height: 22px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    font-weight: 700;
    flex-shrink: 0;
}}

.ref-card code {{
    background: rgba(255,255,255,0.12);
    padding: 2px 6px;
    border-radius: 3px;
    font-family: var(--font-mono);
    font-size: 12px;
}}

/* ── Data Tables ──────────────────────────────────────── */
table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
}}

th {{
    text-align: left;
    padding: 10px 12px;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--twilio-grey-600);
    border-bottom: 2px solid var(--twilio-grey-100);
}}

td {{
    padding: 10px 12px;
    border-bottom: 1px solid var(--twilio-grey-50);
    font-family: var(--font-mono);
    font-size: 12px;
}}

tr:hover td {{
    background: var(--twilio-grey-50);
}}

.status-badge {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 3px;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
}}

.status-confirmed {{ background: #E1F5E8; color: #0A7B3E; }}
.status-delayed {{ background: #FFF0E0; color: #B85C00; }}
.status-on_time, .status-on-time {{ background: #E1F5E8; color: #0A7B3E; }}
.status-cancelled {{ background: #FFE0E3; color: #C41535; }}
.status-platinum {{ background: #EDE0F7; color: #6B21A8; }}
.status-gold {{ background: #FFF7E0; color: #92700C; }}
.status-guest {{ background: var(--twilio-grey-50); color: var(--twilio-grey-600); }}

/* ── Placeholder tabs ─────────────────────────────────── */
.placeholder {{
    text-align: center;
    padding: 60px 24px;
    color: var(--twilio-grey-400);
}}

.placeholder h3 {{
    font-size: 16px;
    margin-bottom: 8px;
    color: var(--twilio-grey-600);
}}

.placeholder p {{
    font-size: 13px;
}}

/* ── Loading / Error ──────────────────────────────────── */
.loading {{
    text-align: center;
    padding: 40px;
    color: var(--twilio-grey-400);
    font-size: 13px;
}}

.error {{
    background: #FFE0E3;
    color: #C41535;
    padding: 12px 16px;
    border-radius: 6px;
    font-size: 13px;
    margin: 12px 0;
}}

/* ── Twilio Products Layout ──────────────────────────── */
.twilio-layout {{
    display: flex;
    gap: 20px;
    min-height: 500px;
}}

.product-sidebar {{
    width: 240px;
    flex-shrink: 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
}}

.product-card {{
    background: var(--twilio-white);
    border: 1px solid var(--twilio-grey-100);
    border-left: 4px solid transparent;
    border-radius: 0 8px 8px 0;
    padding: 16px 18px;
    cursor: pointer;
    transition: all 0.2s;
}}

.product-card:hover {{
    box-shadow: 0 2px 8px rgba(0,0,0,0.06);
    border-left-color: var(--twilio-grey-200);
}}

.product-card.selected {{
    border-left-color: var(--twilio-red);
    background: #FFF0F1;
    box-shadow: 0 2px 12px rgba(0,0,0,0.08);
}}

.product-card .product-name {{
    font-size: 14px;
    font-weight: 600;
    color: var(--twilio-navy);
    margin-bottom: 6px;
}}

.product-card .product-stats {{
    font-size: 12px;
    color: var(--twilio-grey-600);
    font-family: var(--font-mono);
}}

.product-card.coming-soon {{
    opacity: 0.5;
    cursor: default;
}}

.detail-panel {{
    flex: 1;
    min-width: 0;
}}

.detail-panel .detail-title {{
    font-size: 16px;
    font-weight: 700;
    color: var(--twilio-navy);
    margin-bottom: 16px;
    padding-bottom: 10px;
    border-bottom: 2px solid var(--twilio-red);
}}

.detail-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
}}

.detail-card {{
    background: var(--twilio-white);
    border: 1px solid var(--twilio-grey-100);
    border-radius: 8px;
    overflow: hidden;
}}

.detail-card .dc-header {{
    padding: 10px 14px;
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--twilio-grey-600);
    background: var(--twilio-grey-50);
    border-bottom: 1px solid var(--twilio-grey-100);
}}

.detail-card .dc-body {{
    padding: 12px 14px;
    max-height: 250px;
    overflow-y: auto;
    font-size: 13px;
    line-height: 1.6;
}}

.detail-card .dc-body::-webkit-scrollbar {{
    width: 4px;
}}

.detail-card .dc-body::-webkit-scrollbar-thumb {{
    background: var(--twilio-grey-200);
    border-radius: 2px;
}}

.dc-body ul {{
    list-style: none;
    padding: 0;
}}

.dc-body ul li {{
    padding: 6px 0;
    border-bottom: 1px solid var(--twilio-grey-50);
    font-size: 12px;
    line-height: 1.5;
}}

.dc-body ul li:last-child {{
    border-bottom: none;
}}

.dc-body .trait-row {{
    display: flex;
    gap: 8px;
    padding: 4px 0;
    font-size: 12px;
}}

.dc-body .trait-key {{
    color: var(--twilio-grey-600);
    font-weight: 500;
    min-width: 80px;
}}

.dc-body .trait-val {{
    font-family: var(--font-mono);
    font-size: 11px;
    color: var(--twilio-navy);
}}

/* Messages / Transcript */
.msg-bubble {{
    padding: 6px 0;
    font-size: 12px;
    line-height: 1.5;
}}

.msg-author {{
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.3px;
    margin-bottom: 2px;
}}

.msg-author.agent {{ color: var(--twilio-red); }}
.msg-author.customer {{ color: #0A7B3E; }}

.msg-text {{
    color: var(--twilio-navy);
}}

/* Orchestration conversation table */
.conv-row {{
    padding: 8px 0;
    border-bottom: 1px solid var(--twilio-grey-50);
    cursor: pointer;
    font-size: 12px;
    font-family: var(--font-mono);
    transition: background 0.1s;
}}

.conv-row:hover {{
    background: var(--twilio-grey-50);
}}

.conv-row.selected {{
    background: #FFF0F1;
}}

.conv-meta {{
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
}}

.conv-id {{
    font-weight: 600;
    color: var(--twilio-navy);
}}

/* Profile selector */
.profile-selector {{
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 20px;
    padding: 12px 16px;
    background: var(--twilio-white);
    border: 1px solid var(--twilio-grey-100);
    border-radius: 8px;
}}

.profile-selector label {{
    font-size: 13px;
    font-weight: 600;
    color: var(--twilio-grey-600);
    white-space: nowrap;
}}

.profile-selector select {{
    flex: 1;
    padding: 6px 10px;
    border: 1px solid var(--twilio-grey-200);
    border-radius: 4px;
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--twilio-navy);
    background: var(--twilio-white);
    outline: none;
    cursor: pointer;
}}

.profile-selector select:focus {{
    border-color: var(--twilio-red);
}}

.clear-btn {{
    background: transparent;
    color: var(--twilio-grey-600);
    border: 1px solid var(--twilio-grey-200);
    padding: 5px 12px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
    font-family: var(--font-family);
    cursor: pointer;
    transition: all 0.15s;
}}

.clear-btn:hover {{
    color: var(--twilio-red);
    border-color: var(--twilio-red);
}}

.twilio-loading {{
    display: flex;
    align-items: center;
    justify-content: center;
    height: 300px;
    color: var(--twilio-grey-400);
    font-size: 14px;
}}

/* ── Sentiment styles ─────────────────────────────────── */
.sentiment-bar {{
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
    font-size: 12px;
}}

.sentiment-bar .bar-label {{
    width: 60px;
    text-transform: capitalize;
    font-weight: 500;
    color: var(--twilio-grey-600);
}}

.sentiment-bar .bar-track {{
    flex: 1;
    height: 16px;
    background: var(--twilio-grey-50);
    border-radius: 3px;
    overflow: hidden;
}}

.sentiment-bar .bar-fill {{
    height: 100%;
    border-radius: 3px;
    transition: width 0.3s;
}}

.bar-fill.positive {{ background: #0A7B3E; }}
.bar-fill.neutral {{ background: #7AB3E8; }}
.bar-fill.mixed {{ background: #B85C00; }}
.bar-fill.negative {{ background: var(--twilio-red); }}

.sentiment-bar .bar-count {{
    width: 30px;
    text-align: right;
    font-family: var(--font-mono);
    font-size: 11px;
    color: var(--twilio-navy);
}}

.sentiment-timeline {{
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    padding: 8px 0;
}}

.sentiment-dot {{
    width: 14px;
    height: 14px;
    border-radius: 50%;
    border: 1px solid rgba(0,0,0,0.08);
    cursor: default;
}}

.sentiment-dot.positive {{ background: #0A7B3E; }}
.sentiment-dot.neutral {{ background: #7AB3E8; }}
.sentiment-dot.mixed {{ background: #B85C00; }}
.sentiment-dot.negative {{ background: var(--twilio-red); }}

/* ── AWS Infrastructure Tab ──────────────────────────── */
.tab.aws-tab.active {{
    color: #FF9900;
    border-bottom-color: #FF9900;
}}

.aws-layout {{
    display: flex;
    gap: 20px;
    min-height: 500px;
}}

.aws-sidebar {{
    width: 240px;
    flex-shrink: 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
}}

.aws-card {{
    background: var(--twilio-white);
    border: 1px solid var(--twilio-grey-100);
    border-left: 4px solid transparent;
    border-radius: 0 8px 8px 0;
    padding: 16px 18px;
    cursor: pointer;
    transition: all 0.2s;
}}

.aws-card:hover {{
    box-shadow: 0 2px 8px rgba(0,0,0,0.06);
    border-left-color: var(--twilio-grey-200);
}}

.aws-card.selected {{
    border-left-color: #FF9900;
    background: #FFF5E6;
    box-shadow: 0 2px 12px rgba(0,0,0,0.08);
}}

.aws-card .aws-card-name {{
    font-size: 14px;
    font-weight: 600;
    color: var(--twilio-navy);
    margin-bottom: 4px;
}}

.aws-card .aws-card-sub {{
    font-size: 12px;
    color: var(--twilio-grey-600);
}}

.aws-detail-panel {{
    flex: 1;
    min-width: 0;
}}

.aws-detail-panel .aws-detail-title {{
    font-size: 16px;
    font-weight: 700;
    color: var(--twilio-navy);
    margin-bottom: 16px;
    padding-bottom: 10px;
    border-bottom: 2px solid #FF9900;
}}

.log-toolbar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 12px;
}}

.log-toolbar select {{
    padding: 5px 10px;
    border: 1px solid var(--twilio-grey-200);
    border-radius: 4px;
    font-family: var(--font-family);
    font-size: 12px;
    color: var(--twilio-navy);
    background: var(--twilio-white);
    outline: none;
    cursor: pointer;
}}

.log-toolbar select:focus {{
    border-color: #FF9900;
}}

.aws-refresh-btn {{
    background: transparent;
    color: #FF9900;
    border: 1px solid #FF9900;
    padding: 4px 10px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
    font-family: var(--font-family);
    cursor: pointer;
    transition: all 0.15s;
    display: flex;
    align-items: center;
    gap: 4px;
}}

.aws-refresh-btn:hover {{
    background: #FF9900;
    color: var(--twilio-white);
}}

.log-viewer {{
    background: #232F3E;
    border-radius: 8px;
    padding: 16px;
    max-height: 500px;
    overflow-y: auto;
    font-family: var(--font-mono);
    font-size: 12px;
    line-height: 1.6;
}}

.log-viewer::-webkit-scrollbar {{
    width: 6px;
}}

.log-viewer::-webkit-scrollbar-thumb {{
    background: rgba(255,255,255,0.15);
    border-radius: 3px;
}}

.log-line {{
    display: flex;
    gap: 8px;
    padding: 2px 0;
    border-bottom: 1px solid rgba(255,255,255,0.04);
}}

.log-ts {{
    color: #8891AA;
    white-space: nowrap;
    flex-shrink: 0;
    font-size: 11px;
}}

.log-msg {{
    color: #E8E8ED;
    word-break: break-all;
}}

.log-msg.level-warning {{ color: #FF9900; }}
.log-msg.level-error {{ color: #F22F46; }}
.log-msg.level-tool {{ color: #7AB3E8; font-weight: 500; }}
.log-msg.level-perf {{ color: #2ED573; }}
.log-msg.level-call {{ color: #00D2FF; }}

.log-footer {{
    margin-top: 8px;
    font-size: 11px;
    color: var(--twilio-grey-400);
    font-family: var(--font-mono);
}}
{arch_css}
</style>
</head>
<body>

<!-- Top Bar -->
<div class="topbar">
    <div class="topbar-main">
        <div class="topbar-left">
            <h1>SkyOwl Airlines Dashboard</h1>
        </div>
        <div class="topbar-center">Twilio SIGNAL 2026</div>
        <div class="topbar-right">
            <a href="#"
               target="_blank" class="github-btn">GitHub</a>
        </div>
    </div>
    <div class="subtitle">Twilio TAC + Amazon Bedrock AgentCore Reference Architecture</div>
</div>

<!-- Active Calls Banner -->
<div class="active-calls">
    <div class="active-calls-left" id="activeCalls">
        <span class="dot dot-idle"></span>
        <span>No active calls</span>
    </div>
</div>

<!-- Tab Bar -->
<div class="tab-bar">
    <div class="tab active" data-tab="demo">Demo Scenario</div>
    <div class="tab aws-tab" data-tab="logs">AWS Infrastructure</div>
    <div class="tab" data-tab="twilio">Twilio Products</div>
    <div class="tab" data-tab="arch">Architecture</div>
</div>

<!-- Tab 1: Demo Scenario -->
<div class="tab-content active" id="tab-demo">

    <!-- Reference Card -->
    <div class="ref-card">
        <h3>How to Demo</h3>
        <div class="demo-step">
            <span class="step-num">1</span>
            <span>Call <code>{phone}</code></span>
        </div>
        <div class="demo-step">
            <span class="step-num">2</span>
            <span>Say: <code>I'd like to check my reservation. Confirmation code ABC123, last name Smith</code></span>
        </div>
        <div class="demo-step">
            <span class="step-num">3</span>
            <span>Ask about flight status, seat changes, or rebooking options for the delayed OWL-101</span>
        </div>
    </div>

    <!-- Tables Side by Side -->
    <div class="tables-grid">

        <!-- Reservations Table -->
        <div class="card">
            <div class="card-header">
                <span>Reservations &mdash; {res_table}</span>
                <button class="refresh-btn" onclick="loadTables()">&#8635; Refresh</button>
            </div>
            <div class="card-body" id="reservationsTable">
                <div class="loading">Loading reservations...</div>
            </div>
        </div>

        <!-- Flights Table -->
        <div class="card">
            <div class="card-header">
                <span>Flights &mdash; {flights_table}</span>
                <button class="refresh-btn" onclick="loadTables()">&#8635; Refresh</button>
            </div>
            <div class="card-body" id="flightsTable">
                <div class="loading">Loading flights...</div>
            </div>
        </div>

    </div>

</div>

<!-- Tab 2: AWS Infrastructure -->
<div class="tab-content" id="tab-logs">

    <div class="aws-layout">

        <!-- AWS Sidebar -->
        <div class="aws-sidebar">
            <div class="aws-card selected" id="aws-card-server" onclick="selectInfraCard('server')">
                <div class="aws-card-name">ECS</div>
                <div class="aws-card-sub">TAC Server</div>
            </div>
            <div class="aws-card" id="aws-card-agent" onclick="selectInfraCard('agent')">
                <div class="aws-card-name">Bedrock AgentCore</div>
                <div class="aws-card-sub">Support Agent</div>
            </div>
        </div>

        <!-- AWS Detail Panel -->
        <div class="aws-detail-panel">

            <!-- Server Logs -->
            <div id="aws-detail-server">
                <div class="aws-detail-title">ECS &mdash; TAC Server</div>
                <div style="font-size:11px;color:#F2A93B;margin-bottom:8px;font-style:italic">Note: If running locally via ngrok, ECS logs will not exist.</div>
                <div class="log-toolbar">
                    <div>
                        <label style="font-size:12px;color:var(--twilio-grey-600)">Time window:</label>
                        <select id="serverLogMinutes" onchange="loadLogs('server')">
                            <option value="5" selected>Last 5 min</option>
                            <option value="15">Last 15 min</option>
                            <option value="30">Last 30 min</option>
                            <option value="60">Last 1 hour</option>
                        </select>
                    </div>
                    <button class="aws-refresh-btn" onclick="loadLogs('server')">&#8635; Refresh</button>
                    <button class="aws-refresh-btn" id="serverTailBtn" onclick="toggleTail('server')">&#9654; Tail</button>
                </div>
                <div class="log-footer" id="serverLogFooter"></div>
                <div class="log-viewer" id="serverLogViewer">
                    <div style="color:#8891AA;text-align:center;padding:40px">Click Refresh to load logs</div>
                </div>
            </div>

            <!-- Agent Logs -->
            <div id="aws-detail-agent" style="display:none;">
                <div class="aws-detail-title">Bedrock AgentCore &mdash; Support Agent</div>
                <div style="font-size:11px;color:#F2A93B;margin-bottom:8px;font-style:italic">Note: Can also manage state and check logs locally via <code style="background:#2A2D3E;padding:1px 4px;border-radius:3px">agentcore --help</code> inside <code style="background:#2A2D3E;padding:1px 4px;border-radius:3px">./infra/{{project_name}}/</code></div>
                <div class="log-toolbar">
                    <div>
                        <label style="font-size:12px;color:var(--twilio-grey-600)">Time window:</label>
                        <select id="agentLogMinutes" onchange="loadLogs('agent')">
                            <option value="5" selected>Last 5 min</option>
                            <option value="15">Last 15 min</option>
                            <option value="30">Last 30 min</option>
                            <option value="60">Last 1 hour</option>
                        </select>
                    </div>
                    <button class="aws-refresh-btn" onclick="loadLogs('agent')">&#8635; Refresh</button>
                    <button class="aws-refresh-btn" id="agentTailBtn" onclick="toggleTail('agent')">&#9654; Tail</button>
                </div>
                <div class="log-footer" id="agentLogFooter"></div>
                <div class="log-viewer" id="agentLogViewer">
                    <div style="color:#8891AA;text-align:center;padding:40px">Click Refresh to load logs</div>
                </div>
            </div>

        </div>
    </div>
</div>

<!-- Tab 3: Twilio Products -->
<div class="tab-content" id="tab-twilio">

    <div style="color:var(--twilio-grey-400); font-size:12px; margin-bottom:8px; padding:0 4px;">
        All data below is generated and stored by Twilio. Requires a Twilio account.
    </div>

    <!-- Profile Selector -->
    <div class="profile-selector">
        <label>Profile:</label>
        <input type="text" id="profileInput" list="profileList"
               placeholder="Enter or select a profile ID..."
               style="flex:1;padding:6px 10px;border:1px solid var(--twilio-grey-200);border-radius:4px;font-family:var(--font-mono);font-size:12px;color:var(--twilio-navy);outline:none;">
        <datalist id="profileList"></datalist>
        <button class="refresh-btn" onclick="loadFromInput()">Load</button>
        <button class="clear-btn" onclick="clearTwilioData()">Clear</button>
    </div>

    <!-- Products Layout: Sidebar + Detail Panel -->
    <div class="twilio-layout">

        <!-- Product Sidebar -->
        <div class="product-sidebar">
            <div class="product-card selected" id="card-orchestration" onclick="selectProduct('orchestration')">
                <div class="product-name">Conversation Orchestration</div>
                <div class="product-stats" id="stats-orchestration">Select a profile to load</div>
            </div>
            <div class="product-card" id="card-memory" onclick="selectProduct('memory')">
                <div class="product-name">Conversation Memory</div>
                <div class="product-stats" id="stats-memory">Select a profile to load</div>
            </div>
            <div class="product-card" id="card-intelligence" onclick="selectProduct('intelligence')">
                <div class="product-name">Conversation Intelligence</div>
                <div class="product-stats" id="stats-intelligence">Select a profile to load</div>
            </div>
        </div>

        <!-- Detail Panel -->
        <div class="detail-panel">

            <!-- Orchestration Detail (default) -->
            <div id="detail-orchestration">
                <div class="detail-title">Conversation Orchestration</div>
                <div id="orchestration-content">
                    <div class="twilio-loading">Select a profile to view orchestration data</div>
                </div>
            </div>

            <!-- Memory Detail -->
            <div id="detail-memory" style="display:none;">
                <div class="detail-title">Conversation Memory</div>
                <div id="memory-content">
                    <div class="twilio-loading">Select a profile to view conversation memory</div>
                </div>
            </div>

            <!-- Intelligence Detail -->
            <div id="detail-intelligence" style="display:none;">
                <div class="detail-title">Conversation Intelligence</div>
                <div id="intelligence-content">
                    <div class="twilio-loading">Select a profile to view intelligence data</div>
                </div>
            </div>

        </div>
    </div>
</div>

{arch_html}

<script>
// ── Tab switching ──────────────────────────────────────────
document.querySelectorAll('.tab').forEach(tab => {{
    tab.addEventListener('click', () => {{
        document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
        tab.classList.add('active');
        document.getElementById('tab-' + tab.dataset.tab).classList.add('active');
    }});
}});

// ── Active Calls polling (every 2s) ───────────────────────
async function pollActiveCalls() {{
    try {{
        const res = await fetch('/dashboard/api/active-calls');
        const data = await res.json();
        const el = document.getElementById('activeCalls');

        if (data.count > 0) {{
            const callLines = data.calls.map(c => {{
                const convId = c.conversation_id || '';
                const profileId = c.profile_id || 'identifying...';
                return '<span>' + escapeHtml(convId) + '</span>' +
                    '<button class="copy-btn" onclick="copyToClipboard(\\'' + escapeHtml(convId) + '\\', this)" title="Copy">&#128203;</button>' +
                    ' | ' +
                    '<span>' + escapeHtml(profileId) + '</span>' +
                    (profileId !== 'identifying...' ?
                        '<button class="copy-btn" onclick="copyToClipboard(\\'' + escapeHtml(profileId) + '\\', this)" title="Copy">&#128203;</button>' : '');
            }}).join('<br>');

            el.innerHTML = '<span class="dot dot-active"></span>' +
                '<span>Active Calls: ' + data.count + '</span>' +
                '<div class="call-details">' + callLines + '</div>';

            // Auto-populate profile dropdown from active calls
            if (data.calls) {{
                for (const c of data.calls) {{
                    if (c.profile_id && !seenProfiles[c.profile_id]) {{
                        seenProfiles[c.profile_id] = {{ name: 'Unknown' }};
                        updateProfileDropdown();
                    }}
                }}
            }}
        }} else {{
            el.innerHTML = '<span class="dot dot-idle"></span>' +
                '<span>No active calls</span>';
        }}
    }} catch (e) {{
        // Silently ignore polling errors
    }}
}}
// pollActiveCalls interval started at end of script after all declarations

// ── DynamoDB Tables (manual refresh only) ─────────────────
async function loadTables() {{
    try {{
        const res = await fetch('/dashboard/api/tables');
        const data = await res.json();

        if (data.error) {{
            document.getElementById('reservationsTable').innerHTML =
                '<div class="error">' + data.error + '</div>';
            return;
        }}

        renderReservations(data.reservations);
        renderFlights(data.flights);
    }} catch (e) {{
        document.getElementById('reservationsTable').innerHTML =
            '<div class="error">Failed to load tables: ' + e.message + '</div>';
        document.getElementById('flightsTable').innerHTML =
            '<div class="error">Failed to load tables: ' + e.message + '</div>';
    }}
}}

function renderReservations(items) {{
    if (!items.length) {{
        document.getElementById('reservationsTable').innerHTML =
            '<div class="loading">No reservations found</div>';
        return;
    }}

    let html = '<table><thead><tr>' +
        '<th>Code</th><th>Passenger</th><th>Flight</th>' +
        '<th>Route</th><th>Date</th><th>Seat</th>' +
        '<th>Status</th><th>Loyalty</th></tr></thead><tbody>';

    items.forEach(r => {{
        const name = (r.first_name || '') + ' ' + (r.last_name || r.passenger_name || '');
        const route = (r.departure || '') + ' → ' + (r.arrival || '');
        const status = r.ticket_status || r.status || '';
        const loyalty = r.loyalty_status || '';

        html += '<tr>' +
            '<td><strong>' + escapeHtml(r.confirmation_code || '') + '</strong></td>' +
            '<td>' + escapeHtml(name.trim()) + '</td>' +
            '<td>' + escapeHtml(r.flight_number || '') + '</td>' +
            '<td>' + escapeHtml(route) + '</td>' +
            '<td>' + escapeHtml(r.date || '') + '</td>' +
            '<td>' + escapeHtml(r.seat || '') + '</td>' +
            '<td><span class="status-badge status-' + escapeHtml(status) + '">' + escapeHtml(status) + '</span></td>' +
            '<td><span class="status-badge status-' + escapeHtml(loyalty) + '">' + escapeHtml(loyalty) + '</span></td>' +
            '</tr>';
    }});

    html += '</tbody></table>';
    document.getElementById('reservationsTable').innerHTML = html;
}}

function renderFlights(items) {{
    if (!items.length) {{
        document.getElementById('flightsTable').innerHTML =
            '<div class="loading">No flights found</div>';
        return;
    }}

    let html = '<table><thead><tr>' +
        '<th>Flight</th><th>Route</th><th>Departure</th>' +
        '<th>Arrival</th><th>Gate</th><th>Status</th>' +
        '<th>Available Seats</th></tr></thead><tbody>';

    items.forEach(f => {{
        const route = (f.departure || '') + ' → ' + (f.arrival || '');
        const status = f.flight_status || f.status || '';
        const seats = Array.isArray(f.available_seats) ? f.available_seats.join(', ') : '';

        html += '<tr>' +
            '<td><strong>' + escapeHtml(f.flight_number || '') + '</strong></td>' +
            '<td>' + escapeHtml(route) + '</td>' +
            '<td>' + escapeHtml(f.departure_time || '-') + '</td>' +
            '<td>' + escapeHtml(f.arrival_time || '-') + '</td>' +
            '<td>' + escapeHtml(f.gate || '-') + '</td>' +
            '<td><span class="status-badge status-' + escapeHtml(status.replace(' ', '-')) + '">' + escapeHtml(status) + '</span></td>' +
            '<td>' + seats + '</td>' +
            '</tr>';
    }});

    html += '</tbody></table>';
    document.getElementById('flightsTable').innerHTML = html;
}}

// ── Twilio Products ───────────────────────────────────────
let twilioData = null;
let selectedProduct = 'orchestration';
let seenProfiles = {{}};  // {{profile_id: {{name, ...}}}}

// Profile input — load on Enter key or Load button
const profileInput = document.getElementById('profileInput');
profileInput.addEventListener('keydown', function(e) {{
    if (e.key === 'Enter' && this.value.trim()) {{
        loadTwilioData(this.value.trim());
    }}
}});
// Auto-load when selecting from datalist dropdown
profileInput.addEventListener('input', function() {{
    const val = this.value.trim();
    // Check if the value matches a datalist option (user selected from dropdown)
    const opts = document.getElementById('profileList').options;
    for (let i = 0; i < opts.length; i++) {{
        if (opts[i].value === val) {{
            loadTwilioData(val);
            break;
        }}
    }}
}});

function loadFromInput() {{
    const val = profileInput.value.trim();
    if (val) loadTwilioData(val);
}}

// Auto-populate datalist from active calls
function updateProfileDropdown() {{
    const datalist = document.getElementById('profileList');
    datalist.innerHTML = '';
    for (const [pid, info] of Object.entries(seenProfiles)) {{
        const opt = document.createElement('option');
        opt.value = pid;
        opt.label = pid + ' \u2014 ' + (info.name || 'Unknown');
        datalist.appendChild(opt);
    }}
}}

// Select product card
function selectProduct(product) {{
    selectedProduct = product;
    document.querySelectorAll('.product-card').forEach(c => c.classList.remove('selected'));
    document.getElementById('card-' + product).classList.add('selected');
    document.getElementById('detail-orchestration').style.display = product === 'orchestration' ? 'block' : 'none';
    document.getElementById('detail-memory').style.display = product === 'memory' ? 'block' : 'none';
    document.getElementById('detail-intelligence').style.display = product === 'intelligence' ? 'block' : 'none';
}}

// Load all Twilio data for a profile
async function loadTwilioData(profileId) {{
    // Show loading in all panels
    document.getElementById('memory-content').innerHTML = '<div class="twilio-loading">Loading...</div>';
    document.getElementById('orchestration-content').innerHTML = '<div class="twilio-loading">Loading...</div>';
    document.getElementById('intelligence-content').innerHTML = '<div class="twilio-loading">Loading...</div>';
    document.getElementById('stats-memory').textContent = 'Loading...';
    document.getElementById('stats-orchestration').textContent = 'Loading...';
    document.getElementById('stats-intelligence').textContent = 'Loading...';

    try {{
        const res = await fetch('/dashboard/api/twilio/' + profileId);
        twilioData = await res.json();

        if (twilioData.error) {{
            document.getElementById('memory-content').innerHTML = '<div class="error">' + twilioData.error + '</div>';
            return;
        }}

        // Update profile name in seenProfiles
        const name = twilioData.memory?.traits?.Contact?.firstName || 'Unknown';
        seenProfiles[profileId] = {{ name }};
        updateProfileDropdown();

        // Update card stats
        const mem = twilioData.memory;
        document.getElementById('stats-memory').textContent =
            mem.stats.observations + ' observations \u00b7 ' + mem.stats.summaries + ' summaries';

        const orch = twilioData.orchestration;
        const channels = orch.stats.channels.join(', ');
        document.getElementById('stats-orchestration').textContent =
            orch.stats.conversations + ' conversations \u00b7 ' + channels;

        const intel = twilioData.intelligence;
        if (intel && intel.total_conversations) {{
            document.getElementById('stats-intelligence').textContent =
                intel.total_conversations + ' conversations';
        }} else {{
            document.getElementById('stats-intelligence').textContent = 'No intelligence data';
        }}

        // Render all panels
        renderMemoryDetail(twilioData.memory);
        renderOrchestrationDetail(twilioData.orchestration);
        renderIntelligenceDetail(twilioData.intelligence);
    }} catch (e) {{
        document.getElementById('memory-content').innerHTML =
            '<div class="error">Failed to load: ' + e.message + '</div>';
    }}
}}

// Render Memory detail panel
function renderMemoryDetail(memory) {{
    const traits = memory.traits?.Contact || {{}};
    let traitsHtml = '';
    for (const [k, v] of Object.entries(traits)) {{
        traitsHtml += '<div class="trait-row"><span class="trait-key">' + escapeHtml(k) + '</span><span class="trait-val">' + escapeHtml(v) + '</span></div>';
    }}
    if (!traitsHtml) traitsHtml = '<div style="color:var(--twilio-grey-400)">No traits available</div>';

    let obsHtml = '<ul>';
    memory.observations.forEach(o => {{
        obsHtml += '<li>' + escapeHtml(o.content) + '</li>';
    }});
    obsHtml += '</ul>';
    if (!memory.observations.length) obsHtml = '<div style="color:var(--twilio-grey-400)">No observations</div>';

    let sumHtml = '<ul>';
    memory.summaries.forEach(s => {{
        sumHtml += '<li>' + escapeHtml(s.content) + '</li>';
    }});
    sumHtml += '</ul>';
    if (!memory.summaries.length) sumHtml = '<div style="color:var(--twilio-grey-400)">No summaries</div>';

    // Recent messages from orchestration (most recent conversation)
    let msgHtml = '';
    const msgs = twilioData.orchestration?.recent_messages || [];
    if (msgs.length) {{
        msgs.forEach(m => {{
            const authorClass = m.author_type === 'AGENT' ? 'agent' : 'customer';
            msgHtml += '<div class="msg-bubble"><div class="msg-author ' + authorClass + '">' +
                escapeHtml(m.author_type) + '</div><div class="msg-text">' + escapeHtml(m.text || '') + '</div></div>';
        }});
    }} else {{
        msgHtml = '<div style="color:var(--twilio-grey-400)">No recent messages</div>';
    }}

    document.getElementById('memory-content').innerHTML =
        '<div class="detail-grid">' +
        '<div class="detail-card"><div class="dc-header">Customer Profile</div><div class="dc-body">' + traitsHtml + '</div></div>' +
        '<div class="detail-card"><div class="dc-header">Observations</div><div class="dc-body">' + obsHtml + '</div></div>' +
        '<div class="detail-card"><div class="dc-header">Conversation Summaries</div><div class="dc-body">' + sumHtml + '</div></div>' +
        '<div class="detail-card"><div class="dc-header">Recent Messages</div><div class="dc-body">' + msgHtml + '</div></div>' +
        '</div>';
}}

// Render Orchestration detail panel
// Layout: Participants + Conversations side-by-side (top), Transcript below (full width)
function renderOrchestrationDetail(orch) {{
    if (!orch.conversations.length) {{
        document.getElementById('orchestration-content').innerHTML =
            '<div style="color:var(--twilio-grey-400);padding:40px;text-align:center">No conversations found</div>';
        return;
    }}

    // Participants (from most recent conversation)
    const parts = orch.conversations[0]?.participants || [];
    let partHtml = '<div class="detail-card">' +
        '<div class="dc-header">Participants</div><div class="dc-body"><table style="width:100%"><thead><tr>' +
        '<th>Type</th><th>Profile ID</th><th>Address</th><th>Channel</th></tr></thead><tbody>';
    parts.forEach(p => {{
        partHtml += '<tr><td><span class="status-badge status-' + escapeHtml(p.type.toLowerCase()) + '">' + escapeHtml(p.type) + '</span></td>' +
            '<td style="font-family:var(--font-mono);font-size:11px">' + escapeHtml(p.profile_id || '\u2014') + '</td>' +
            '<td style="font-family:var(--font-mono);font-size:11px">' + escapeHtml(p.address) + '</td>' +
            '<td>' + escapeHtml(p.channel) + '</td></tr>';
    }});
    partHtml += '</tbody></table></div></div>';

    // Conversations table
    let convHtml = '<div class="detail-card">' +
        '<div class="dc-header">Conversations</div><div class="dc-body" style="max-height:200px">';

    orch.conversations.forEach((c, i) => {{
        const date = c.created_at ? new Date(c.created_at).toLocaleString() : '';
        const selected = i === 0 ? ' selected' : '';
        convHtml += '<div class="conv-row' + selected + '" onclick="loadConvMessages(\\'' + escapeHtml(c.conversation_id) + '\\', this)">' +
            '<div class="conv-meta">' +
            '<span class="conv-id">' + escapeHtml(c.conversation_id) + '</span>' +
            '<span class="status-badge status-' + escapeHtml(c.status.toLowerCase()) + '">' + escapeHtml(c.status) + '</span>' +
            '<span>' + escapeHtml(c.channel) + '</span>' +
            '<span>' + escapeHtml(String(c.message_count)) + ' msgs</span>' +
            '<span style="color:var(--twilio-grey-400)">' + date + '</span>' +
            '</div></div>';
    }});
    convHtml += '</div></div>';

    // Transcript (most recent conversation) — full width below
    let txHtml = '<div class="detail-card"><div class="dc-header">Transcript</div>' +
        '<div class="dc-body" id="transcriptBody" style="max-height:300px">';
    const msgs = orch.recent_messages || [];
    if (msgs.length) {{
        msgs.forEach(m => {{
            const authorClass = m.author_type === 'AGENT' ? 'agent' : 'customer';
            txHtml += '<div class="msg-bubble"><div class="msg-author ' + authorClass + '">' +
                escapeHtml(m.author_type) + '</div><div class="msg-text">' + escapeHtml(m.text || '') + '</div></div>';
        }});
    }} else {{
        txHtml += '<div style="color:var(--twilio-grey-400)">No transcript available</div>';
    }}
    txHtml += '</div></div>';

    document.getElementById('orchestration-content').innerHTML =
        '<div class="detail-grid" style="margin-bottom:16px">' + partHtml + convHtml + '</div>' +
        txHtml;
}}

// Render Intelligence detail panel — last 2 conversations
function renderIntelligenceDetail(intel) {{
    if (!intel || !intel.conversations || !intel.conversations.length) {{
        document.getElementById('intelligence-content').innerHTML =
            '<div style="color:var(--twilio-grey-400);padding:40px;text-align:center">No intelligence data available.<br>Make a call to generate sentiment and summary data.</div>';
        return;
    }}

    let html = '<div style="font-size:12px;color:var(--twilio-grey-600);margin-bottom:16px">Last ' + intel.conversations.length + ' conversations</div>';

    intel.conversations.forEach(conv => {{
        const stats = conv.stats || {{}};
        const total = (stats.positive || 0) + (stats.neutral || 0) + (stats.mixed || 0) + (stats.negative || 0);
        const pct = (n) => total > 0 ? Math.round((n / total) * 100) : 0;

        // Conversation ID header
        html += '<div style="font-family:var(--font-mono);font-size:11px;color:var(--twilio-grey-600);margin-bottom:8px;padding-bottom:4px;border-bottom:1px solid var(--twilio-grey-100)">' + conv.conversation_id + '</div>';

        // Summary + Distribution side by side
        html += '<div class="detail-grid" style="margin-bottom:12px">';

        // Summary card
        html += '<div class="detail-card"><div class="dc-header">Post-Conversation Summary</div><div class="dc-body">' +
            (conv.summary ? escapeHtml(conv.summary) : '<span style="color:var(--twilio-grey-400)">No summary available</span>') +
            '</div></div>';

        // Distribution card
        let distHtml = '<div class="detail-card"><div class="dc-header">Sentiment Distribution</div><div class="dc-body">';
        ['positive', 'neutral', 'mixed', 'negative'].forEach(label => {{
            const count = stats[label] || 0;
            const width = pct(count);
            distHtml += '<div class="sentiment-bar">' +
                '<span class="bar-label">' + label + '</span>' +
                '<div class="bar-track"><div class="bar-fill ' + label + '" style="width:' + width + '%"></div></div>' +
                '<span class="bar-count">' + count + '</span>' +
                '</div>';
        }});
        distHtml += '</div></div>';
        html += distHtml;

        html += '</div>';  // close detail-grid

        // Timeline — full width
        html += '<div class="detail-card" style="margin-bottom:24px"><div class="dc-header">Sentiment Timeline</div><div class="dc-body">';
        html += '<div class="sentiment-timeline">';
        if (conv.sentiments && conv.sentiments.length) {{
            conv.sentiments.forEach(s => {{
                html += '<div class="sentiment-dot ' + s.label + '" title="' + s.label + '"></div>';
            }});
        }} else {{
            html += '<span style="color:var(--twilio-grey-400)">No sentiment data</span>';
        }}
        html += '</div></div></div>';
    }});

    document.getElementById('intelligence-content').innerHTML = html;
}}

// Lazy-load messages for a specific conversation
async function loadConvMessages(convId, rowEl) {{
    // Update selected row
    document.querySelectorAll('.conv-row').forEach(r => r.classList.remove('selected'));
    if (rowEl) rowEl.classList.add('selected');

    const body = document.getElementById('transcriptBody');
    if (body) body.innerHTML = '<div style="color:var(--twilio-grey-400);text-align:center;padding:20px">Loading transcript...</div>';

    try {{
        const res = await fetch('/dashboard/api/twilio/conversation/' + convId + '/messages');
        const data = await res.json();
        let html = '';
        if (data.messages && data.messages.length) {{
            data.messages.forEach(m => {{
                const authorClass = m.author_type === 'AGENT' ? 'agent' : 'customer';
                html += '<div class="msg-bubble"><div class="msg-author ' + authorClass + '">' +
                    escapeHtml(m.author_type) + '</div><div class="msg-text">' + escapeHtml(m.text || '') + '</div></div>';
            }});
        }} else {{
            html = '<div style="color:var(--twilio-grey-400)">No transcript available</div>';
        }}
        if (body) body.innerHTML = html;
    }} catch(e) {{
        if (body) body.innerHTML = '<div class="error">Failed to load transcript</div>';
    }}
}}

// Clear all Twilio data
function clearTwilioData() {{
    twilioData = null;
    document.getElementById('profileInput').value = '';
    document.getElementById('memory-content').innerHTML = '<div class="twilio-loading">Select a profile to view conversation memory</div>';
    document.getElementById('orchestration-content').innerHTML = '<div class="twilio-loading">Select a profile to view orchestration data</div>';
    document.getElementById('intelligence-content').innerHTML = '<div class="twilio-loading">Select a profile to view intelligence data</div>';
    document.getElementById('stats-memory').textContent = 'Select a profile to load';
    document.getElementById('stats-orchestration').textContent = 'Select a profile to load';
    document.getElementById('stats-intelligence').textContent = 'Select a profile to load';
}}

// ── AWS Infrastructure ────────────────────────────────────
let selectedInfraCard = 'server';

function selectInfraCard(card) {{
    selectedInfraCard = card;
    document.querySelectorAll('.aws-card').forEach(c => c.classList.remove('selected'));
    document.getElementById('aws-card-' + card).classList.add('selected');
    document.getElementById('aws-detail-server').style.display = card === 'server' ? 'block' : 'none';
    document.getElementById('aws-detail-agent').style.display = card === 'agent' ? 'block' : 'none';
}}

// Tail toggle — polls logs every 3 seconds
let tailIntervals = {{}};

function toggleTail(source) {{
    const btn = document.getElementById(source + 'TailBtn');
    if (tailIntervals[source]) {{
        clearInterval(tailIntervals[source]);
        tailIntervals[source] = null;
        btn.innerHTML = '&#9654; Tail';
    }} else {{
        loadLogs(source);
        tailIntervals[source] = setInterval(() => loadLogs(source), 3000);
        btn.innerHTML = '&#9632; Stop';
    }}
}}

async function loadLogs(source) {{
    const minutesEl = document.getElementById(source + 'LogMinutes');
    const minutes = minutesEl ? minutesEl.value : 5;
    const viewer = document.getElementById(source + 'LogViewer');
    const footer = document.getElementById(source + 'LogFooter');

    viewer.innerHTML = '<div style="color:#8891AA;text-align:center;padding:40px">Loading logs...</div>';
    if (footer) footer.textContent = '';

    try {{
        const res = await fetch('/dashboard/api/logs/' + source + '?minutes=' + minutes);
        const data = await res.json();

        if (data.error) {{
            viewer.innerHTML = '<div style="color:#F22F46;padding:12px">' + data.error + '</div>';
            return;
        }}

        if (!data.logs || !data.logs.length) {{
            viewer.innerHTML = '<div style="color:#8891AA;text-align:center;padding:40px">No logs found in the last ' + minutes + ' minutes</div>';
            if (footer) footer.textContent = 'Log group: ' + (data.log_group || 'unknown');
            return;
        }}

        let html = '';
        data.logs.forEach(log => {{
            // Timestamp: HH:MM:SS.mmm (24-hour with milliseconds from CloudWatch)
            const d = new Date(log.timestamp);
            const ts = d.toTimeString().slice(0, 8) + '.' + String(d.getMilliseconds()).padStart(3, '0');

            // Strip Python logging timestamp prefix from message (e.g., "2026-04-19 16:23:34,313 - ")
            let msg = (log.message || '').replace(/^\\d{{4}}-\\d{{2}}-\\d{{2}} \\d{{2}}:\\d{{2}}:\\d{{2}}[,.]?\\d* - /, '');

            // Determine log level for coloring (3 colors + existing error/tool)
            let levelClass = '';
            if (msg.includes('WARNING') || msg.includes('warning')) levelClass = 'level-warning';
            else if (msg.includes('ERROR') || msg.includes('error') || msg.includes('Traceback')) levelClass = 'level-error';
            else if (msg.includes('Tool call') || msg.includes('Tool #') || msg.includes('Tool result')) levelClass = 'level-tool';
            else if (msg.includes('Bedrock AgentCore connected') || msg.includes('TTFT') || msg.includes('Agent total response time') || msg.includes('Bedrock invocation') || msg.includes('Presigned URL generated')) levelClass = 'level-perf';
            else if (msg.includes('[voice]') || msg.includes('CONVERSATION') || msg.includes('WebSocket') || msg.includes('connection open') || msg.includes('connection closed') || msg.includes('Voice prompt') || msg.includes('Interrupt') || msg.includes('WS message')) levelClass = 'level-call';

            html += '<div class="log-line">' +
                '<span class="log-ts">' + ts + '</span>' +
                '<span class="log-msg ' + levelClass + '">' + escapeHtml(msg) + '</span>' +
                '</div>';
        }});

        viewer.innerHTML = html;
        // Auto-scroll to bottom
        viewer.scrollTop = viewer.scrollHeight;

        if (footer) {{
            footer.textContent = data.count + ' events | Log group: ' + (data.log_group || 'unknown');
        }}
    }} catch (e) {{
        viewer.innerHTML = '<div style="color:#F22F46;padding:12px">Failed to load logs: ' + e.message + '</div>';
    }}
}}

function escapeHtml(text) {{
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}}

function copyToClipboard(text, btn) {{
    navigator.clipboard.writeText(text).then(() => {{
        btn.classList.add('copied');
        const orig = btn.innerHTML;
        btn.innerHTML = '&#10003;';
        setTimeout(() => {{
            btn.classList.remove('copied');
            btn.innerHTML = orig;
        }}, 1000);
    }});
}}

{arch_js}

// ── Initialize ────────────────────────────────────────────
// All declarations above, now safe to call
loadTables();
setInterval(pollActiveCalls, 2000);
pollActiveCalls();
archInit();
</script>

</body>
</html>"""
