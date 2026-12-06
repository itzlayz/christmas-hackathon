// @ts-nocheck
// TODO: 

const telegramApp = window.Telegram?.WebApp;

if (telegramApp && telegramApp.platform !== "unknown") {
    telegramApp.ready();
    telegramApp.expand();

    if (telegramApp.isVersionAtLeast("6.9")) {
        telegramApp.setHeaderColor("#1a2340");
        telegramApp.setBackgroundColor("#2e3860");
    }
}

const startParam = telegramApp?.initDataUnsafe?.start_param;
if (startParam?.startsWith("invite_") && !location.pathname.startsWith("/invite/")) {
    location.replace("/invite/" + encodeURIComponent(startParam.slice(7)));
}

const inviteAuto = document.getElementById("invite-auto");
if (inviteAuto && telegramApp?.initData && !sessionStorage.getItem("invite-login-tried")) {
    sessionStorage.setItem("invite-login-tried", "1");
    document.getElementById("invite-status")?.removeAttribute("hidden");
    fetch("/login/telegram", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ init_data: telegramApp.initData }),
    }).then((response) => {
        if (response.status === 204) {
            sessionStorage.removeItem("invite-login-tried");
            location.reload();
        } else {
            document.getElementById("invite-status")?.setAttribute("hidden", "");
        }
    }).catch(() => document.getElementById("invite-status")?.setAttribute("hidden", ""));
}

const telegramLoginButton = document.getElementById("telegram-login");

if (telegramLoginButton && telegramApp?.initData) {
    let signingIn = false;
    let useCode = false;

    telegramLoginButton.addEventListener("click", async (event) => {
        if (useCode || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        if (signingIn) return;
        signingIn = true;
        telegramLoginButton.setAttribute("aria-busy", "true");
        try {
            const response = await fetch("/login/telegram", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ init_data: telegramApp.initData }),
            });
            if (response.status === 204) {
                window.location.assign("/groups");
                return;
            }
            showError("Вход из Mini App не удался. Можно подтвердить вход в боте.");
        } catch {
            showError("Сайт не ответил. Можно попробовать подтвердить вход в боте.");
        } finally {
            signingIn = false;
            telegramLoginButton.removeAttribute("aria-busy");
        }
        useCode = true;
        telegramLoginButton.textContent = "Подтвердить вход в боте";
    });
}

const telegramLoginStatus = document.getElementById("telegram-login-status");
if (telegramLoginStatus) {
    async function checkTelegramLogin() {
        try {
            const response = await fetch("/login/telegram/status", { method: "POST" });
            if (response.status === 204) {
                window.location.replace("/groups");
                return;
            }
            if (response.status === 410 || response.status === 409) {
                telegramLoginStatus.textContent = response.status === 410
                    ? "Ссылка истекла. Обнови страницу, чтобы получить новую."
                    : "Не удалось выбрать аккаунт. Войди по почте.";
                return;
            }
            telegramLoginStatus.textContent = response.status === 202
                ? "Ждём подтверждения…"
                : "Не удалось проверить вход. Пробуем снова…";
        } catch {
            telegramLoginStatus.textContent = "Не удалось проверить вход. Пробуем снова…";
        }
        setTimeout(checkTelegramLogin, 2000);
    }

    checkTelegramLogin();
}
