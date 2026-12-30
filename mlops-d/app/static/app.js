const API = "";

let token = "";
let currentConversationId = null;
let isBusy = false;

const tokenInput = document.getElementById("token");
const loginButton = document.getElementById("login");
const statusElement = document.getElementById("connection-status");
const conversationList = document.getElementById("conversation-list");
const messagesElement = document.getElementById("messages");
const chatTitle = document.getElementById("chat-title");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const newChatButton = document.getElementById("new-chat");

async function api(path, options = {}) {
    const response = await fetch(API + path, {
        ...options,
        headers: {
            "Authorization": `Bearer ${token}`,
            ...(options.body ? {"Content-Type": "application/json"} : {}),
            ...options.headers
        }
    });

    if (!response.ok) {
        let detail = `HTTP ${response.status}`;

        try {
            const data = await response.json();
            detail = typeof data.detail === "string"
                ? data.detail
                : JSON.stringify(data.detail || data);
        } catch {}

        throw new Error(detail);
    }

    if (response.status === 204) return null;
    return response.json();
}

function setStatus(message) {
    statusElement.textContent = message;
}

function setBusy(value) {
    isBusy = value;
    messageInput.disabled = value || !token || !currentConversationId;
    sendButton.disabled = value || !token || !currentConversationId;
    newChatButton.disabled = value || !token;
}

function showWelcome() {
    messagesElement.replaceChildren();

    const welcome = document.createElement("div");
    welcome.className = "welcome";

    const heading = document.createElement("h2");
    heading.textContent = "Здравствуйте!";

    const paragraph = document.createElement("p");
    paragraph.textContent = "Выберите диалог или создайте новый.";

    welcome.append(heading, paragraph);
    messagesElement.append(welcome);
}

function addMessage(role, content) {
    const message = document.createElement("div");
    message.className = `message ${role}`;

    const label = document.createElement("div");
    label.className = "message-role";
    label.textContent = role === "user" ? "Вы" : "Building Assistant";

    const text = document.createElement("div");
    text.className = "message-content";
    text.textContent = content;

    message.append(label, text);
    messagesElement.append(message);
    messagesElement.scrollTop = messagesElement.scrollHeight;

    return text;
}

function showTool(name, status) {
    const message = document.createElement("div");
    message.className = "message assistant";

    const label = document.createElement("div");
    label.className = "message-role";
    label.textContent = "Инструмент";

    const text = document.createElement("div");
    text.textContent = `${name}: ${status}`;

    message.append(label, text);
    messagesElement.append(message);
    messagesElement.scrollTop = messagesElement.scrollHeight;
}
function addProposalButton(answerElement) {
    const content = answerElement.textContent;

    const match = content.match(
        /ID предложения:\*{0,2}\s*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/i
    );

    if (!match) return;

    const proposalId = match[1];
    const message = answerElement.parentElement;

    if (message.querySelector(".confirm-proposal")) return;

    const button = document.createElement("button");
    button.className = "confirm-proposal";
    button.textContent = "Подтвердить создание заявки";

    const result = document.createElement("div");
    result.className = "proposal-result";

    button.addEventListener("click", async () => {
        if (button.disabled) return;

        button.disabled = true;
        button.textContent = "Подтверждение...";

        try {
            const data = await api(
                `/proposals/${proposalId}/confirm`,
                { method: "POST" }
            );

            const ticketId =
                data.ticket?.ticket_id || data.ticket_id;

            result.textContent = data.duplicate
                ? `Заявка уже была создана. ID: ${ticketId}`
                : `Заявка успешно создана! ID: ${ticketId}`;

            button.textContent = "Заявка подтверждена";

        } catch (error) {
            result.textContent =
                `Не удалось подтвердить: ${error.message}`;

            button.disabled = false;
            button.textContent = "Повторить подтверждение";
        }
    });

    message.append(button, result);
}
async function loadConversations() {
    const conversations = await api("/conversations");

    conversationList.replaceChildren();

    if (conversations.length === 0) {
        const empty = document.createElement("div");
        empty.className = "muted";
        empty.textContent = "Пока нет диалогов";
        conversationList.append(empty);
        return;
    }

    for (const conversation of conversations) {
        const item = document.createElement("div");
        item.className = "conversation-item";

        if (conversation.conversation_id === currentConversationId) {
            item.classList.add("active");
        }

        item.textContent = conversation.title || "Новый диалог";
        item.title = item.textContent;

        item.addEventListener("click", () => {
            openConversation(conversation.conversation_id);
        });

        conversationList.append(item);
    }
}

async function loadMessages(conversationId) {
    const messages = await api(
        `/conversations/${conversationId}/messages`
    );

    messagesElement.replaceChildren();

    if (messages.length === 0) {
        const empty = document.createElement("div");
        empty.className = "welcome";
        empty.textContent = "Напишите первое сообщение.";
        messagesElement.append(empty);
        return;
    }

    for (const message of messages) {
        const element = addMessage(
            message.role,
            message.content
        );

        if (message.role === "assistant") {
            addProposalButton(element);
        }
    }
}

async function openConversation(conversationId) {
    if (isBusy) return;

    currentConversationId = conversationId;
    chatTitle.textContent = "Диалог";
    setBusy(false);

    try {
        await loadMessages(conversationId);
        await loadConversations();
    } catch (error) {
        setStatus(`Ошибка: ${error.message}`);
    }
}

async function createConversation() {
    const conversation = await api("/conversations", {
        method: "POST",
        headers: {
            "Idempotency-Key": crypto.randomUUID()
        },
        body: JSON.stringify({
            title: "Новый диалог"
        })
    });

    currentConversationId = conversation.conversation_id;
    chatTitle.textContent = "Новый диалог";

    await loadMessages(currentConversationId);
    await loadConversations();

    messageInput.focus();
}

async function connect() {
    const enteredToken = tokenInput.value.trim();

    if (!enteredToken) {
        setStatus("Введите токен");
        return;
    }

    token = enteredToken;
    loginButton.disabled = true;

    try {
        const user = await api("/me");

        setStatus(
            `Подключено: ${user.user_id} (${user.tenant_id})`
        );

        await loadConversations();

        messageInput.disabled = false;
        newChatButton.disabled = false;

        if (conversationList.children.length > 0) {
            const first = conversationList.querySelector(
                ".conversation-item"
            );

            if (first) first.click();
        } else {
            showWelcome();
        }

        loginButton.textContent = "Подключено";
        tokenInput.disabled = true;

    } catch (error) {
        token = "";
        setStatus(`Ошибка подключения: ${error.message}`);
    } finally {
        loginButton.disabled = false;
    }
}

async function streamResponse(requestId, answerElement) {
    const response = await fetch(
        `/requests/${requestId}/stream`,
        {
            headers: {
                "Authorization": `Bearer ${token}`
            }
        }
    );

    if (!response.ok) {
        throw new Error(`Ошибка SSE: HTTP ${response.status}`);
    }

    if (!response.body) {
        throw new Error("Потоковый ответ недоступен");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let lastEventId = "0";

    while (true) {
        const {value, done} = await reader.read();

        if (done) break;

        buffer += decoder.decode(value, {stream: true});

        const blocks = buffer.split("\n\n");
        buffer = blocks.pop();

        for (const block of blocks) {
            let eventName = "message";
            let data = null;

            for (const line of block.split("\n")) {
                if (line.startsWith("id:")) {
                    lastEventId = line.slice(3).trim();
                } else if (line.startsWith("event:")) {
                    eventName = line.slice(6).trim();
                } else if (line.startsWith("data:")) {
                    const value = line.slice(5).trim();

                    try {
                        data = JSON.parse(value);
                    } catch {
                        data = {};
                    }
                }
            }

            if (!data) continue;

            if (eventName === "delta") {
                answerElement.textContent += data.text || "";
                messagesElement.scrollTop = messagesElement.scrollHeight;
            }

            if (eventName === "tool") {
                showTool(data.name, data.status);
            }

            if (eventName === "error") {
                throw new Error(data.message || "Ошибка агента");
            }

            if (eventName === "completed") {
                answerElement.textContent = data.answer || answerElement.textContent;
            }
        }
    }

    return lastEventId;
}

async function sendMessage(event) {
    event.preventDefault();

    const content = messageInput.value.trim();

    if (!content || !currentConversationId || isBusy) return;

    const idempotencyKey = crypto.randomUUID();

    addMessage("user", content);

    messageInput.value = "";
    setBusy(true);
    setStatus("Агент формирует ответ...");

    const answerElement = addMessage("assistant", "");

    try {
        const request = await api(
            `/conversations/${currentConversationId}/messages`,
            {
                method: "POST",
                headers: {
                    "Idempotency-Key": idempotencyKey
                },
                body: JSON.stringify({content})
            }
        );

        await streamResponse(request.request_id, answerElement);

        addProposalButton(answerElement);

        setStatus("Ответ получен");

        await loadConversations();

    } catch (error) {
        answerElement.textContent =
            `Не удалось получить ответ: ${error.message}`;

        setStatus("Ошибка обработки сообщения");
    } finally {
        setBusy(false);
        messageInput.focus();
    }
}

loginButton.addEventListener("click", connect);

tokenInput.addEventListener("keydown", event => {
    if (event.key === "Enter") connect();
});

newChatButton.addEventListener("click", async () => {
    if (!token || isBusy) return;

    try {
        await createConversation();
        setStatus("Новый диалог создан");
    } catch (error) {
        setStatus(`Ошибка: ${error.message}`);
    }
});

messageForm.addEventListener("submit", sendMessage);

messageInput.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        messageForm.requestSubmit();
    }
});

showWelcome();
setBusy(false);
