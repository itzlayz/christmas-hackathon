// @ts-nocheck
const errorBox = document.getElementById("request-error");
const items = document.getElementById("items");
const messages = document.getElementById("messages");
const confirmation = document.getElementById("confirmation");
const confirmationQuestion = document.getElementById("confirmation-question");

const drawPreview = document.getElementById("draw-preview");
const motion = matchMedia("(prefers-reduced-motion: reduce)");

let drawing = false;
let drawTimer;
let pendingSubmission = null;
let confirmedForm = null;

function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
}

function clearItem(item) {
    for (const input of item.querySelectorAll("input")) {
        input.value = "";
    }

    item.querySelector("input").focus();
}

document.addEventListener("submit", (event) => {
    const form = event.target;
    const question = form.dataset.confirm;

    if (!question || form === confirmedForm) {
        return;
    }

    event.preventDefault();

    askConfirmation(question, { form, submitter: event.submitter });
});

document.addEventListener("htmx:confirm", (event) => {
    const { question, elt, issueRequest } = event.detail;
    if (!question) return;

    event.preventDefault();
    askConfirmation(question, { elt, issueRequest });
});

function askConfirmation(question, submission) {
    if (pendingSubmission || drawing) return;

    pendingSubmission = submission;
    confirmationQuestion.textContent = question;
    confirmation.showModal();
}

confirmation.addEventListener("cancel", () => {
    pendingSubmission = null;
});

confirmation.addEventListener("submit", (event) => {
    event.preventDefault();
    confirmation.close();

    const submission = pendingSubmission;
    pendingSubmission = null;

    if (event.submitter?.value !== "yes" || !submission) {
        return;
    }

    if (submission.issueRequest) {
        if (submission.elt.isConnected) submission.issueRequest(true);
        return;
    }

    const { form, submitter } = submission;
    if (!form.isConnected) return;

    if (form.hasAttribute("data-draw")) {
        drawing = true;
        if (drawPreview && !motion.matches) {
            animateDraw();
            drawTimer = setTimeout(() => {
                drawPreview.close();
                submitConfirmed(form, submitter);
            }, 1600);
            return;
        }
    }
    submitConfirmed(form, submitter);
});

function submitConfirmed(form, submitter) {
    confirmedForm = form;
    try {
        form.requestSubmit(submitter ?? undefined);
    } finally {
        confirmedForm = null;
    }
}

function animateDraw() {
    const ring = drawPreview.querySelector(".draw-ring");
    const members = Array.from(document.querySelectorAll("[data-member]")).slice(0, 6);

    ring.querySelectorAll(".draw-name").forEach((name) => name.remove());
    members.forEach((member, index) => {
        const angle = 2 * Math.PI * index / members.length;
        const name = document.createElement("span");
        name.className = "draw-name";
        name.style.left = (50 + 32 * Math.sin(angle)) + "%";
        name.style.top = (50 - 42 * Math.cos(angle)) + "%";
        const label = document.createElement("span");
        label.textContent = member.textContent;
        name.append(label);
        ring.append(name);
    });
    drawPreview.showModal();
}

drawPreview?.addEventListener("cancel", (event) => event.preventDefault());

window.addEventListener("pagehide", () => {
    clearTimeout(drawTimer);
    drawing = false;
    pendingSubmission = null;
    if (drawPreview?.open) drawPreview.close();
    if (confirmation.open) confirmation.close();
});

function animateGift(gift, button) {
    const duration = 1300;
    const jumpAt = 0.4;

    const frame = (offset, y, angle, sx, sy, easing = "ease-in-out") => ({
        offset,
        easing,
        transform: `translateY(${y}%) rotate(${angle}deg) scale(${sx}, ${sy})`,
    });

    gift.style.transformOrigin = "50% 90%";

    gift.animate(
        [
            frame(0, 0, 0, 1, 1),
            
            // присел
            frame(0.08, 0, 0, 1.15, 0.82),
            
            // тряска по нарастающей
            frame(0.14, 0, -8, 1.1, 0.88),
            frame(0.20, 0, 11, 1.1, 0.88),
            frame(0.26, 0, -15, 1.12, 0.86),
            frame(0.32, 0, 18, 1.12, 0.86),

            // сжался перед прыжком
            frame(jumpAt, 0, 0, 1.3, 0.65, "cubic-bezier(0.1, 0.8, 0.3, 1)"),

            // взлёт и сальтуха
            frame(0.55, -48, 270, 0.8, 1.25, "ease-out"),

            // завис
            frame(0.65, -55, 370, 1.05, 0.95, "cubic-bezier(0.6, 0, 1, 0.6)"),

            // удар об змелю
            frame(0.75, 0, 360, 1.35, 0.65, "ease-out"),

            // отскоки
            frame(0.84, -16, 352, 0.9, 1.12, "ease-in"),
            frame(0.91, 0, 363, 1.12, 0.88, "ease-out"),
            frame(0.96, -4, 359, 0.97, 1.03, "ease-in"),
            frame(1, 0, 360, 1, 1),
        ],
        { duration }
    );

    setTimeout(() => scatterSnow(button), duration * jumpAt);
}

function scatterSnow(button) {
    if (motion.matches) return;
    const { left, top, width, height } = button.getBoundingClientRect();
    const burst = document.createElement("div");
    burst.className = "snow-burst";
    burst.setAttribute("aria-hidden", "true");
    burst.style.left = (left + width / 2) + "px";
    burst.style.top = (top + height / 2) + "px";
    document.querySelector(".snow-burst")?.remove();
    document.body.append(burst);

    for (let i = 0; i < 36; i++) {
        const angle = Math.random() * Math.PI * 2;
        const radius = width * (0.35 + Math.random() * 0.65);
        const flake = document.createElement("span");
        flake.style.setProperty("--x", (Math.cos(angle) * radius) + "px");
        flake.style.setProperty("--y", (Math.sin(angle) * radius - 24) + "px");
        burst.append(flake);
    }
    setTimeout(() => burst.remove(), 800);
}

document.addEventListener("click", async (event) => {
    const button = event.target.closest("button");
    if (!button) {
        return;
    }

    if (button.matches(".stage-gift") && !motion.matches) {
        const gift = button.querySelector("img");
        if (gift.getAnimations().length) return;

        animateGift(gift, button);
    }

    if (button.dataset.copy) {
        try {
            await navigator.clipboard.writeText(button.dataset.copy);
            button.textContent = "Ссылка скопирована";
        } catch {
            const link = button.parentElement.querySelector("input[readonly]");
            link.focus();
            link.select();
            showError("Не удалось скопировать ссылку, попробуй скопировать вручную.");
        }
    }

    if (button.hasAttribute("data-add")) {
        const item = items.querySelector(".item").cloneNode(true);
        items.append(item);
        clearItem(item);
    }

    if (button.hasAttribute("data-remove")) {
        const item = button.closest(".item");
        const nextItem = item.nextElementSibling || item.previousElementSibling;

        if (nextItem) {
            item.remove();
            nextItem.querySelector("input").focus();
        } else {
            clearItem(item);
        }
    }
});

if (messages) {
    document.addEventListener("htmx:configRequest", (event) => {
        if (event.detail.target === messages && document.visibilityState === "visible") {
            event.detail.headers["X-Chat-Visible"] = "1";
        }
    });

    messages.scrollTop = messages.scrollHeight;

    let messageCount = messages.querySelectorAll(".bubble").length;
    let previousScrollTop = 0;
    let followMessages = true;

    document.addEventListener("htmx:beforeSwap", (event) => {
        if (event.detail.target !== messages || !event.detail.shouldSwap) return;

        const fragment = document.createElement("template");
        fragment.innerHTML = event.detail.serverResponse;
        const incoming = fragment.content.children;
        const existing = messages.children;
        const sameHistory = incoming.length >= existing.length &&
            Array.from(existing).every((bubble, index) =>
                bubble.className.replace(" bubble-new", "") === incoming[index].className &&
                bubble.textContent === incoming[index].textContent
            );

        if (sameHistory && incoming.length === existing.length) {
            event.detail.shouldSwap = false;
            return;
        }

        if (sameHistory && messageCount > 0) {
            event.detail.swapOverride = "beforeend";
            event.detail.serverResponse = Array.from(incoming)
                .slice(existing.length)
                .map((bubble) => bubble.outerHTML)
                .join("");
        }

        previousScrollTop = messages.scrollTop;
        followMessages = messages.scrollHeight - previousScrollTop - messages.clientHeight < 24;
    });

    document.addEventListener("htmx:afterSwap", (event) => {
        if (event.detail.target !== messages) return;
        const bubbles = messages.querySelectorAll(".bubble");
        for (let index = messageCount; index < bubbles.length; index++) {
            bubbles[index].classList.add("bubble-new");
        }
        messageCount = bubbles.length;
        messages.scrollTop = followMessages ? messages.scrollHeight : previousScrollTop;
    });
}

document.addEventListener("htmx:beforeSwap", (event) => {
    if (event.detail.target?.id !== "gift-progress" || !event.detail.shouldSwap) return;
    const fragment = document.createElement("template");
    fragment.innerHTML = event.detail.serverResponse;
    const next = fragment.content.firstElementChild;
    const current = event.detail.target;
    if (next && current.innerHTML === next.innerHTML &&
        current.getAttribute("hx-trigger") === next.getAttribute("hx-trigger")) {
        event.detail.shouldSwap = false;
    }
});

document.addEventListener("htmx:afterRequest", (event) => {
    const { elt, failed, successful, xhr } = event.detail;
    const polling = elt === messages || elt?.id === "gift-progress";
    const actionError = !errorBox.hidden && errorBox.dataset.source === "action";

    if (polling && actionError) {
        return;
    }

    if (failed) {
        errorBox.dataset.source = polling ? "poll" : "action";
        if (xhr.status === 404) {
            showError("Запрошенные данные не найдены.");
            return;
        }
        showError(
            polling
                ? "Не удалось обновить данные. Пробуем снова."
                : "Не удалось выполнить действие. Попробуй ещё раз."
        );
    } else if (successful) {
        errorBox.hidden = true;
    }
});


const scheduledPhase = document.getElementById("members")?.dataset.scheduleAt;
const scheduleDelay = Date.parse(scheduledPhase) - Date.now() + 1000;
if (scheduleDelay >= 0 && scheduleDelay <= 2147483647) {
    setTimeout(() => {
        document.getElementById("members")?.dispatchEvent(new Event("schedule-due"));
    }, scheduleDelay);
}

if (document.body.hasAttribute("data-presence")) {
    function pingPresence() {
        if (document.visibilityState === "visible") {
            fetch("/presence", { method: "POST" })
                .then((response) => {
                    if (response.redirected) window.location.assign(response.url);
                })
                .catch(() => {});
        }
    }

    document.addEventListener("visibilitychange", pingPresence);
    window.addEventListener("pageshow", pingPresence);
    setInterval(pingPresence, 25000);
}
