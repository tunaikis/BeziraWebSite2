// Admin paneli: "Çıkış Yap" butonu oturumu kapatıp giriş sayfasına döner.
const logoutButton = document.getElementById("logout-button");

logoutButton.addEventListener("click", async () => {
    logoutButton.disabled = true;
    try {
        const response = await fetch("/api/admin/logout", { method: "POST" });
        const result = await response.json();
        window.location.href = result.redirect;
    } catch {
        alert("Çıkış yapılamadı, sunucuya ulaşılamadı. Lütfen tekrar deneyin.");
        logoutButton.disabled = false;
    }
});
