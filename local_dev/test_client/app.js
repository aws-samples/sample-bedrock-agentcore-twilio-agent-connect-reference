/**
 * SkyOwl Voice Test Client
 *
 * Connects directly to the agent's WebSocket endpoint (agentcore dev on port 8080).
 * Uses Web Speech API for STT (speech-to-text) and TTS (text-to-speech).
 *
 * Protocol (BedrockAgentCoreApp @app.websocket):
 *   → send: {"type": "setup", "callSid": "...", "from": "...", "to": "..."}
 *   → send: {"type": "prompt", "voicePrompt": "user speech text"}
 *   ← recv: {"type": "text", "token": "...", "last": true/false}
 *
 * Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-websocket.html
 */

const wsUrlInput = document.getElementById('wsUrl');
const connectBtn = document.getElementById('connectBtn');
const tacModeCheckbox = document.getElementById('tacMode');
const talkBtn = document.getElementById('talkBtn');
const talkHint = document.getElementById('talkHint');
const chat = document.getElementById('chat');
const logs = document.getElementById('logs');
const clearLogsBtn = document.getElementById('clearLogs');
const clearChatBtn = document.getElementById('clearChat');
const wsStatus = document.getElementById('wsStatus');
const wsStatusText = document.getElementById('wsStatusText');
const speechStatus = document.getElementById('speechStatus');
const speechStatusText = document.getElementById('speechStatusText');

let ws = null;
let recognition = null;
let synthesis = window.speechSynthesis;
let isListening = false;
let isSpeaking = false;
let sessionId = null;
let tacParams = null; // Stores conversationId, profileId, etc. from /twiml

// Toggle WebSocket URL when TAC mode checkbox changes
tacModeCheckbox.addEventListener('change', () => {
    if (tacModeCheckbox.checked) {
        wsUrlInput.value = 'ws://localhost:8010/ws';
    } else {
        wsUrlInput.value = 'ws://localhost:8080/ws';
    }
});

function generateSessionId() {
    return 'test-' + Math.random().toString(36).substring(2, 15);
}

// Check Speech API support
if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
    log('error', 'Speech Recognition not supported. Use Chrome.');
    speechStatusText.textContent = 'Not Supported';
} else {
    speechStatus.classList.add('connected');
    initSpeechRecognition();
}

function log(type, message) {
    const entry = document.createElement('div');
    entry.className = `log-entry ${type}`;
    const time = new Date().toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
    let arrow = '';
    if (type === 'send') arrow = '<span class="arrow">→</span> ';
    else if (type === 'recv') arrow = '<span class="arrow">←</span> ';
    entry.innerHTML = `<span class="timestamp">${time}</span> ${arrow}${escapeHtml(message)}`;
    logs.appendChild(entry);
    logs.scrollTop = logs.scrollHeight;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function addMessage(type, text) {
    const msg = document.createElement('div');
    msg.className = `message ${type}`;
    let label = type === 'user' ? 'You' : type === 'agent' ? 'SkyOwl' : '';
    let html = label ? `<div class="label">${label}</div>` : '';
    html += escapeHtml(text);
    msg.innerHTML = html;
    chat.appendChild(msg);
    chat.scrollTop = chat.scrollHeight;
}

// ---------------------------------------------------------------------------
// WebSocket — connects to agent directly (port 8080) or via TAC (port 8010)
// ---------------------------------------------------------------------------
connectBtn.addEventListener('click', async () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.close();
        return;
    }

    const url = wsUrlInput.value;
    const useTac = tacModeCheckbox.checked;

    log('info', `Connecting to ${url}${useTac ? ' (via TAC)' : ' (direct)'}...`);
    wsStatus.classList.remove('connected');
    wsStatus.classList.add('connecting');
    wsStatusText.textContent = 'Connecting...';
    connectBtn.textContent = 'Connecting...';
    connectBtn.disabled = true;
    tacParams = null;

    // Fetch Twilio phone number from TAC server's /local-config endpoint
    // This reads TWILIO_TAC_PHONE_NUMBER from .env so each developer uses their own number
    let twilioPhoneNumber = '+15551234567'; // fallback if fetch fails
    if (useTac) {
        try {
            const tacBaseUrl = url.replace('ws://', 'http://').replace('wss://', 'https://').replace('/ws', '');
            const configResp = await fetch(`${tacBaseUrl}/local-config`);
            if (configResp.ok) {
                const config = await configResp.json();
                twilioPhoneNumber = config.phone_number || twilioPhoneNumber;
                log('info', `Fetched Twilio phone number from .env: ${twilioPhoneNumber}`);
            } else {
                log('info', `Could not fetch /local-config (${configResp.status}), using fallback: ${twilioPhoneNumber}`);
            }
        } catch (err) {
            log('info', `Could not fetch /local-config, using fallback: ${twilioPhoneNumber}`);
        }
    }

    // TAC mode: call /twiml first to create Maestro conversation and get params
    if (useTac) {
        try {
            const tacBaseUrl = url.replace('ws://', 'http://').replace('wss://', 'https://').replace('/ws', '');
            sessionId = generateSessionId();
            log('info', `POST ${tacBaseUrl}/twiml (creating Maestro conversation)...`);

            const formData = new URLSearchParams();
            formData.append('From', '+15551234567');
            formData.append('To', twilioPhoneNumber);
            formData.append('CallSid', sessionId);

            const resp = await fetch(`${tacBaseUrl}/twiml`, { method: 'POST', body: formData });
            if (!resp.ok) {
                const errText = await resp.text();
                log('error', `/twiml ${resp.status}: ${errText}`);
                throw new Error(`/twiml returned ${resp.status}`);
            }

            const twimlXml = await resp.text();
            log('info', `Request: From=${formData.get('From')} To=${formData.get('To')} CallSid=${sessionId}`);
            log('recv', `TwiML response:\n${twimlXml}`);

            // Parse <Parameter name="..." value="..."> elements from TwiML
            const parser = new DOMParser();
            const doc = parser.parseFromString(twimlXml, 'text/xml');
            const params = doc.querySelectorAll('Parameter');
            tacParams = {};
            params.forEach(p => {
                tacParams[p.getAttribute('name')] = p.getAttribute('value');
            });

            log('info', `Maestro conversation: ${tacParams.conversationId || 'unknown'}`);
            log('info', `Profile: ${tacParams.profileId || 'none'}`);
        } catch (err) {
            log('error', `TAC /twiml failed: ${err.message}`);
            wsStatus.classList.remove('connecting');
            wsStatusText.textContent = 'Disconnected';
            connectBtn.textContent = 'Connect';
            connectBtn.disabled = false;
            return;
        }
    }

    try {
        ws = new WebSocket(url);

        ws.onopen = () => {
            if (!useTac) sessionId = generateSessionId();
            log('info', `Connected (session: ${sessionId})`);
            wsStatus.classList.remove('connecting');
            wsStatus.classList.add('connected');
            wsStatusText.textContent = 'Connected';
            connectBtn.textContent = 'Disconnect';
            connectBtn.disabled = false;
            talkBtn.disabled = false;
            talkHint.textContent = 'Click to start talking';

            // Send setup message — include customParameters when in TAC mode
            const setupMsg = {
                type: 'setup',
                callSid: sessionId,
                from: '+15551234567',
                to: twilioPhoneNumber,
            };
            if (useTac && tacParams) {
                setupMsg.customParameters = tacParams;
            }
            sendWsMessage(setupMsg);
            addMessage('system', `🔗 Connected${useTac ? ' via TAC' : ''} (session: ${sessionId})`);
        };

        ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            // Token-level logging handled in handleAgentMessage (logs once on last=true)
            handleAgentMessage(data);
        };

        ws.onerror = () => { log('error', 'WebSocket error'); };

        ws.onclose = () => {
            log('info', 'Disconnected');
            wsStatus.classList.remove('connected', 'connecting');
            wsStatusText.textContent = 'Disconnected';
            connectBtn.textContent = 'Connect';
            connectBtn.disabled = false;
            talkBtn.disabled = true;
            talkHint.textContent = 'Connect first';
            ws = null;
        };
    } catch (err) {
        log('error', `Failed: ${err.message}`);
        wsStatus.classList.remove('connecting');
        connectBtn.textContent = 'Connect';
        connectBtn.disabled = false;
    }
});

function sendWsMessage(msg) {
    if (ws && ws.readyState === WebSocket.OPEN) {
        const json = JSON.stringify(msg);
        log('send', json);
        ws.send(json);
    }
}

// ---------------------------------------------------------------------------
// Handle agent messages — streaming tokens with typing effect
// ---------------------------------------------------------------------------
let currentAgentMsg = null;
let pendingText = '';

function handleAgentMessage(data) {
    if (data.type === 'text') {
        const token = data.token || '';

        if (!currentAgentMsg) {
            currentAgentMsg = document.createElement('div');
            currentAgentMsg.className = 'message agent';
            currentAgentMsg.innerHTML = '<div class="label">SkyOwl</div><span class="content"></span>';
            chat.appendChild(currentAgentMsg);
        }

        pendingText += token;
        // Normalize: ensure space after sentence-ending punctuation
        const displayText = pendingText.replace(/([.!?])([A-Z])/g, '$1 $2');
        currentAgentMsg.querySelector('.content').textContent = displayText;
        chat.scrollTop = chat.scrollHeight;

        if (data.last) {
            // Log the complete response once (not each token)
            if (pendingText.trim()) {
                log('recv', JSON.stringify({type: 'text', token: pendingText.trim(), last: true}));
                speak(pendingText);
            }
            currentAgentMsg = null;
            pendingText = '';
        }
    } else if (data.type === 'tool_start') {
        log('recv', `[Tool: ${data.tool}]`);
        addMessage('system', `[Tool: ${data.tool}]`);
    } else if (data.type === 'tool_result') {
        log('recv', `[Result: ${data.status || 'success'}]`);
    } else if (data.type === 'end') {
        addMessage('system', 'Call ended');
        log('recv', JSON.stringify(data));
        synthesis.cancel();
        currentAgentMsg = null;
        pendingText = '';
    }
}

// ---------------------------------------------------------------------------
// Speech Recognition — click to talk, auto-detects end of speech
// ---------------------------------------------------------------------------
function initSpeechRecognition() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    recognition = new SpeechRecognition();
    recognition.continuous = false;      // Stops after one utterance
    recognition.interimResults = false;  // Only final results
    recognition.lang = 'en-US';

    // Accumulate transcript — only send when recognition fully ends
    let lastTranscript = '';

    recognition.onstart = () => {
        isListening = true;
        lastTranscript = '';
        talkBtn.classList.add('listening');
        talkBtn.textContent = '🔴 Listening...';
        talkHint.textContent = 'Speak now...';
        log('info', 'Listening...');
    };

    recognition.onresult = (event) => {
        // Keep updating with the latest final result (don't send yet)
        const transcript = event.results[event.results.length - 1][0].transcript;
        if (transcript.trim()) {
            lastTranscript = transcript.trim();
        }
    };

    recognition.onerror = (event) => {
        if (event.error !== 'aborted' && event.error !== 'no-speech') {
            log('error', `Speech error: ${event.error}`);
        }
        lastTranscript = '';
        stopListening();
    };

    recognition.onend = () => {
        // Send the final transcript only when recognition fully stops
        if (lastTranscript) {
            log('info', `You said: "${lastTranscript}"`);
            addMessage('user', lastTranscript);
            sendWsMessage({ type: 'prompt', voicePrompt: lastTranscript, lang: 'en-US' });
            lastTranscript = '';
        }
        stopListening();
    };
}

talkBtn.addEventListener('click', () => {
    if (talkBtn.disabled) return;

    if (isListening) {
        recognition.stop();
    } else {
        // Stop TTS if agent is speaking — simulates interrupt
        if (isSpeaking) {
            synthesis.cancel();
            isSpeaking = false;
            sendWsMessage({ type: 'interrupt' });
            log('info', 'Interrupted agent');
        }
        try { recognition.start(); } catch (err) { log('error', `Can't start: ${err.message}`); }
    }
});

function stopListening() {
    isListening = false;
    talkBtn.classList.remove('listening');
    talkBtn.textContent = '🎤 Talk';
    talkHint.textContent = 'Click to start talking';
}

// ---------------------------------------------------------------------------
// TTS — speak agent responses
// ---------------------------------------------------------------------------
function speak(text) {
    if (!synthesis) return;
    synthesis.cancel();

    // Normalize: ensure space after sentence-ending punctuation (LLM tokens may omit it)
    text = text.replace(/([.!?])([A-Z])/g, '$1 $2');

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = 'en-US';
    utterance.rate = 1.0;

    const voices = synthesis.getVoices();
    const voice = voices.find(v => v.name.includes('Samantha') || v.name.includes('Google') || v.lang.startsWith('en'));
    if (voice) utterance.voice = voice;

    utterance.onstart = () => { isSpeaking = true; };
    utterance.onend = () => { isSpeaking = false; };
    utterance.onerror = () => { isSpeaking = false; };

    synthesis.speak(utterance);
}

if (synthesis) synthesis.onvoiceschanged = () => synthesis.getVoices();

// Clear buttons
clearLogsBtn.addEventListener('click', () => { logs.innerHTML = ''; });
clearChatBtn.addEventListener('click', () => { chat.innerHTML = ''; });

log('info', 'Ready — Click Connect to start');
