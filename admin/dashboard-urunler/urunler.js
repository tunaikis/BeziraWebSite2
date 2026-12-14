// Admin paneli - Ürünler bölümü.
// Ortak fonksiyonlar (api, askConfirm, leaveChecks) dashboard.js'ten gelir;
// bu dosya ondan SONRA yüklenmelidir.

// ---------- Ürün formu ----------
const productDialog = document.getElementById("product-dialog");
const productForm = document.getElementById("product-form");
const productFormError = document.getElementById("product-form-error");
const productCategorySelect = document.getElementById("product-category");

const photoInput = document.getElementById("product-photo");
const photoPreview = document.getElementById("product-photo-preview");
const photoPlaceholder = document.getElementById("product-photo-placeholder");
const photoRemoveButton = document.getElementById("product-photo-remove");

let photoPreviewUrl = null;   // seçilen fotoğrafın geçici adresi (işi bitince bırakılır)

// ---------- Fotoğraf ----------
function showPhoto(file) {
    if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    photoPreviewUrl = file ? URL.createObjectURL(file) : null;

    if (photoPreviewUrl) {
        photoPreview.src = photoPreviewUrl;
    } else {
        photoPreview.removeAttribute("src");
    }
    photoPreview.hidden = !file;
    photoPlaceholder.hidden = Boolean(file);
    photoRemoveButton.hidden = !file;
}

photoInput.addEventListener("change", () => {
    const file = photoInput.files[0];
    // accept="..." yalnızca seçim penceresini süzer; başka dosya yine seçilebilir
    if (file && !file.type.startsWith("image/")) {
        productFormError.textContent = "Lütfen bir fotoğraf dosyası seçin (JPG, PNG ya da WEBP).";
        photoInput.value = "";
        showPhoto(null);
        return;
    }
    productFormError.textContent = "";
    showPhoto(file);
});

photoRemoveButton.addEventListener("click", () => {
    photoInput.value = "";
    showPhoto(null);
});

// ---------- Kategori seçimi ----------
// Seçenekleri veritabanındaki (kayıtlı) kategorilerden doldurur
async function loadCategoryOptions() {
    // İlk seçenek ("Kategori seçin") kalır, eskiler silinir
    productCategorySelect.querySelectorAll("option:not([value=''])").forEach((option) => option.remove());
    try {
        const { categories } = await api("/api/admin/categories");
        if (categories.length === 0) {
            productFormError.textContent = "Henüz kategori yok. Önce Kategoriler bölümünden kategori ekleyin.";
            return;
        }
        categories.forEach((category) => {
            // textContent: kategori adı HTML olarak yorumlanmaz
            const option = document.createElement("option");
            option.value = category.id;
            option.textContent = category.is_active ? category.name_tr : `${category.name_tr} (Pasif)`;
            productCategorySelect.appendChild(option);
        });
    } catch (error) {
        productFormError.textContent = "Kategoriler yüklenemedi: " + error.message;
    }
}

// ---------- Açma / kapama ----------
function resetProductForm() {
    productForm.reset();   // alanlar boş, kategori "Kategori seçin", aktiflik açık
    productFormError.textContent = "";
    showPhoto(null);
}

// "+ Ekle": formu boş haliyle aç
document.getElementById("product-add-button").addEventListener("click", () => {
    resetProductForm();
    productDialog.showModal();
    loadCategoryOptions();
});

// Çarpı ya da Esc: önce sor. Evet -> kapat (formdaki bilgiler atılır), Hayır -> forma devam
async function askCloseProductForm() {
    if (await askConfirm("Yaptığınız değişiklikler silinecek.")) {
        resetProductForm();
        productDialog.close();
    }
}

document.getElementById("product-close").addEventListener("click", askCloseProductForm);

productDialog.addEventListener("cancel", (event) => {
    event.preventDefault();   // Esc uyarı sormadan kapatmasın
    askCloseProductForm();
});

// Kaydet: ürün hemen veritabanına kaydedilir.
// Boş zorunlu alanları tarayıcı zaten engelliyor (required).
const productFormSaveButton = document.getElementById("product-form-save");

productForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    productFormError.textContent = "";

    const nameTr = productForm.name_tr.value.trim();
    const nameEn = productForm.name_en.value.trim();
    // Sadece boşluktan oluşan adlar "required"ı geçer; burada yakalanır
    if (!nameTr || !nameEn) {
        productFormError.textContent = "Ürün adları boş olamaz.";
        return;
    }

    // Fotoğraf dosyası da gideceği için JSON değil FormData gönderilir
    const data = new FormData();
    data.append("name_tr", nameTr);
    data.append("name_en", nameEn);
    data.append("category_id", productForm.category_id.value);
    data.append("price", productForm.price.value.trim());
    data.append("description_tr", productForm.description_tr.value.trim());
    data.append("description_en", productForm.description_en.value.trim());
    data.append("is_active", productForm.is_active.checked ? "1" : "0");   // sağda (yeşil) = 1
    if (photoInput.files[0]) {
        data.append("photo", photoInput.files[0]);
    }

    productFormSaveButton.disabled = true;
    try {
        await api("/api/admin/products", "POST", data);
        resetProductForm();
        productDialog.close();
    } catch (error) {
        // Kaydedilmedi: form açık kalır, bilgiler silinmez, tekrar denenebilir
        productFormError.textContent = error.message;
    } finally {
        productFormSaveButton.disabled = false;
    }
});
