// ---------- Çıkış ----------
// "Çıkış Yap" butonu oturumu kapatıp giriş sayfasına döner.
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

// ---------- Kategori ekleme formu ----------
const categoryDialog = document.getElementById("category-dialog");
const categoryForm = document.getElementById("category-form");
const discardDialog = document.getElementById("discard-dialog");

// "+ Ekle": formu boş haliyle aç
document.getElementById("category-add-button").addEventListener("click", () => {
    categoryForm.reset();   // isimler boş, aktiflik açık (varsayılan)
    categoryDialog.showModal();
});

// Çarpı: hemen kapatma, önce uyarı göster
document.getElementById("category-close").addEventListener("click", () => {
    discardDialog.showModal();
});

// Esc tuşu da çarpı gibi davransın: uyarı sormadan kapanmasın
categoryDialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    discardDialog.showModal();
});

// Evet: girilenleri sil, formu kapat, kategoriler sayfasına dön
document.getElementById("discard-yes").addEventListener("click", () => {
    discardDialog.close();
    categoryForm.reset();
    categoryDialog.close();
});

// Hayır (ya da uyarıdayken Esc): uyarıyı kapat, forma devam et
document.getElementById("discard-no").addEventListener("click", () => {
    discardDialog.close();
});

// Kaydet: backend henüz yok. Şimdilik sadece sayfanın yenilenmesini engelliyoruz;
// tarayıcı boş alanları zaten engelliyor (required). Kayıt işlemi backend ile eklenecek.
categoryForm.addEventListener("submit", (event) => {
    event.preventDefault();
});
