// Admin panelinin ORTAK kodu: tüm bölümler (Kategoriler, Ürünler...) bunları kullanır.
// Bölümlere özel kod kendi klasöründedir (ör. dashboard-kategoriler/kategoriler.js)
// ve bu dosyadan SONRA yüklenir.

// ---------- Sunucuyla konuşma ----------
// İstek gönderir, JSON cevabı döner; oturum düşmüşse giriş sayfasına döner.
// body bir FormData ise (ör. fotoğraflı form) olduğu gibi, değilse JSON olarak gönderilir.
async function api(url, method = "GET", body = undefined) {
    const options = { method, headers: {} };
    if (body instanceof FormData) {
        options.body = body;   // Content-Type'ı (multipart) tarayıcı kendisi koyar
    } else if (body !== undefined) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
    }
    const response = await fetch(url, options);
    if (response.status === 401) {
        window.location.href = "/admin/";
        throw new Error("Oturum kapalı.");
    }
    const result = await response.json();
    if (!response.ok || !result.ok) {
        const error = new Error(result.error || "İşlem başarısız oldu.");
        error.status = response.status;
        throw error;
    }
    return result;
}

// ---------- Evet / Hayır uyarısı ----------
// askConfirm("mesaj") -> Evet'e basılırsa true, Hayır'a (ya da Esc'e) basılırsa false
const confirmDialog = document.getElementById("confirm-dialog");
const confirmText = document.getElementById("confirm-text");

function askConfirm(message) {
    confirmText.textContent = message;
    confirmDialog.returnValue = "";
    confirmDialog.showModal();
    return new Promise((resolve) => {
        confirmDialog.addEventListener("close", () => resolve(confirmDialog.returnValue === "yes"), { once: true });
    });
}

document.getElementById("confirm-yes").addEventListener("click", () => confirmDialog.close("yes"));
document.getElementById("confirm-no").addEventListener("click", () => confirmDialog.close("no"));

// ---------- Kaydedilmemiş değişiklik kontrolleri ----------
// Her bölüm, "çıkılabilir mi?" diye soran kendi fonksiyonunu buraya ekler:
//   leaveChecks.push(async () => true /* çıkılabilir */ || false /* kal */);
const leaveChecks = [];

// Tüm bölümler izin verirse true
async function canLeavePage() {
    for (const check of leaveChecks) {
        if (!(await check())) return false;
    }
    return true;
}

// ---------- Çıkış ----------
const logoutButton = document.getElementById("logout-button");

logoutButton.addEventListener("click", async () => {
    if (!(await canLeavePage())) return;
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
