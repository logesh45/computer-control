// WebSocket client for Computer Control Agent chat UI
(function () {
    const messagesEl = document.getElementById('messages');
    const inputEl = document.getElementById('message-input');
    const sendBtn = document.getElementById('send-btn');
    const statusIndicator = document.getElementById('status-indicator');
    const statusText = document.getElementById('status-text');
    const confirmDialog = document.getElementById('confirm-dialog');
    const confirmMessage = document.getElementById('confirm-message');
    const confirmYes = document.getElementById('confirm-yes');
    const confirmNo = document.getElementById('confirm-no');

    let ws = null;
    let reconnectDelay = 1000;
    let currentPlanId = null;
    let commandHistory = [];
    let historyIndex = -1;

    function connect() {
        const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
        ws = new WebSocket(`${protocol}//${location.host}/ws`);

        ws.onopen = () => {
            reconnectDelay = 1000;
            console.log('Connected');
        };

        ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            handleMessage(data);
        };

        ws.onclose = () => {
            console.log('Disconnected, reconnecting...');
            setTimeout(connect, reconnectDelay);
            reconnectDelay = Math.min(reconnectDelay * 2, 30000);
            updateStatus('stopped', 'Disconnected');
        };

        ws.onerror = () => ws.close();
    }

    function handleMessage(data) {
        switch (data.type) {
            case 'status':
                updateStatus(data.state.toLowerCase(), data.message);
                break;
            case 'progress':
                addProgress(`Step ${data.step}/${data.total}: ${data.action}`);
                break;
            case 'response':
                addMessage('agent', data.content, data.screenshot);
                break;
            case 'error':
                addError(data.message);
                break;
            case 'confirm':
                showConfirmation(data.message, data.plan_id);
                break;
        }
    }

    function updateStatus(state, message) {
        statusIndicator.className = state;
        statusText.textContent = message || state;
    }

    function addMessage(role, content, screenshot) {
        const el = document.createElement('div');
        el.className = `message ${role}`;
        el.innerHTML = formatContent(content);

        if (screenshot) {
            const img = document.createElement('img');
            img.className = 'screenshot';
            img.src = `data:image/png;base64,${screenshot}`;
            el.appendChild(img);
        }

        messagesEl.appendChild(el);
        scrollToBottom();
    }

    function addProgress(text) {
        // Update or create progress message
        let existing = messagesEl.querySelector('.message.progress:last-child');
        if (!existing) {
            existing = document.createElement('div');
            existing.className = 'message progress';
            messagesEl.appendChild(existing);
        }
        existing.textContent = text;
        scrollToBottom();
    }

    function addError(message) {
        const el = document.createElement('div');
        el.className = 'message error';
        el.textContent = message;
        messagesEl.appendChild(el);
        scrollToBottom();
    }

    function showConfirmation(message, planId) {
        currentPlanId = planId;
        confirmMessage.textContent = message;
        confirmDialog.classList.remove('hidden');
    }

    function hideConfirmation() {
        confirmDialog.classList.add('hidden');
        currentPlanId = null;
    }

    function formatContent(text) {
        // Basic markdown: code blocks, inline code, bold
        let html = text
            .replace(/```(\w*)\n([\s\S]*?)```/g, '<pre><code>$2</code></pre>')
            .replace(/`([^`]+)`/g, '<code>$1</code>')
            .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
            .replace(/\n/g, '<br>');
        return html;
    }

    function scrollToBottom() {
        messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function sendMessage() {
        const text = inputEl.value.trim();
        if (!text || !ws || ws.readyState !== WebSocket.OPEN) return;

        addMessage('user', text);
        ws.send(JSON.stringify({ type: 'message', content: text }));

        commandHistory.push(text);
        historyIndex = commandHistory.length;
        inputEl.value = '';
        inputEl.style.height = 'auto';
    }

    // Event listeners
    sendBtn.addEventListener('click', sendMessage);

    inputEl.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
        // Command history navigation
        if (e.key === 'ArrowUp' && !inputEl.value) {
            if (historyIndex > 0) {
                historyIndex--;
                inputEl.value = commandHistory[historyIndex];
            }
            e.preventDefault();
        }
        if (e.key === 'ArrowDown' && !inputEl.value) {
            if (historyIndex < commandHistory.length - 1) {
                historyIndex++;
                inputEl.value = commandHistory[historyIndex];
            } else {
                historyIndex = commandHistory.length;
                inputEl.value = '';
            }
            e.preventDefault();
        }
        // Escape to cancel
        if (e.key === 'Escape') {
            if (ws && ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ type: 'cancel' }));
            }
        }
    });

    // Auto-resize textarea
    inputEl.addEventListener('input', () => {
        inputEl.style.height = 'auto';
        inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + 'px';
    });

    // Confirmation buttons
    confirmYes.addEventListener('click', () => {
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({
                type: 'confirm_response',
                plan_id: currentPlanId,
                approved: true,
            }));
        }
        hideConfirmation();
    });

    confirmNo.addEventListener('click', () => {
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({
                type: 'confirm_response',
                plan_id: currentPlanId,
                approved: false,
            }));
        }
        hideConfirmation();
    });

    // Connect on load
    connect();
})();
