// Admin giriş formu: bilgileri sunucuya gönderir, doğruysa dashboard'a yönlendirir.
const form = document.querySelector(".login-box");
const errorBox = document.getElementById("login-error");
const button = form.querySelector("button");

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.textContent = "";
    button.disabled = true;

    try {
        const response = await fetch("/api/admin/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                email: form.email.value,
                password: form.password.value,
            }),
        });
        const result = await response.json();

        if (result.ok) {
            window.location.href = result.redirect;
            return;
        }
        errorBox.textContent = result.error || "Giriş başarısız.";
        form.password.value = "";
    } catch {
        errorBox.textContent = "Sunucuya ulaşılamadı. Lütfen tekrar deneyin.";
    } finally {
        button.disabled = false;
    }
});
