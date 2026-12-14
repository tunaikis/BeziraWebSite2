// Admin paneli - Ürünler bölümü.
// Ortak fonksiyonlar (api, askConfirm, leaveChecks) dashboard.js'ten gelir;
// bu dosya ondan SONRA yüklenmelidir.

// ---------- Ürün tablosu ----------
const productRows = document.getElementById("product-rows");
const productEmpty = document.getElementById("product-empty");
const productRowTemplate = document.getElementById("product-row-template");

function showProductMessage(text, isError = false) {
    productEmpty.textContent = text;
    productEmpty.classList.toggle("error", isError);
    productEmpty.hidden = false;
}

// Bir ürün için satır oluşturur. Tüm yazılar textContent ile konur:
// ürün bilgileri HTML olarak yorumlanmaz (XSS'e karşı güvenli).
function buildProductRow(product) {
    const row = productRowTemplate.content.firstElementChild.cloneNode(true);
    row.dataset.id = product.id;
    row.querySelector(".name-tr").textContent = product.name_tr;
    row.querySelector(".name-en").textContent = product.name_en;
    row.querySelector(".price").textContent = `${product.price} ₺`;
    row.querySelector(".category-name").textContent = product.category_name;

    for (const lang of ["tr", "en"]) {
        const description = row.querySelector(`.description-${lang}`);
        description.textContent = product[`description_${lang}`] || "—";
        description.title = product[`description_${lang}`];   // kesilen açıklamanın tamamı
    }

    const badge = row.querySelector(".status-badge");
    badge.textContent = product.is_active ? "Aktif" : "Pasif";
    badge.classList.toggle("active", product.is_active);
    badge.classList.toggle("passive", !product.is_active);

    const thumb = row.querySelector(".product-thumb");
    if (product.image_path) {
        thumb.src = product.image_path;
        thumb.alt = product.name_tr;
        thumb.hidden = false;
    } else {
        row.querySelector(".no-photo").hidden = false;
    }
    return row;
}

const productsById = new Map();   // id -> ürün (son yüklemedeki hali)

function renderProducts(products) {
    closeProductMenu();
    productsById.clear();
    products.forEach((product) => productsById.set(product.id, product));
    productRows.replaceChildren(...products.map(buildProductRow));
    if (products.length === 0) {
        showProductMessage("Henüz ürün eklenmedi.");
    } else {
        productEmpty.hidden = true;
    }
}

// Veritabanındaki ürünleri yükler
async function loadProducts() {
    try {
        const { products } = await api("/api/admin/products");
        renderProducts(products);
    } catch (error) {
        showProductMessage("Ürünler yüklenemedi: " + error.message, true);
    }
}

loadProducts();

// Kategoriler bölümünde ürünlerin sırası kaydedilince tablo yeni sırayla yenilensin
document.addEventListener("product-order-saved", loadProducts);

// Ürün eklenince / silinince Kategoriler'deki ürün sayıları da güncellensin
function notifyProductsChanged() {
    document.dispatchEvent(new CustomEvent("products-changed"));
}

// ---------- "..." menüsü: Düzenle / Sil ----------
// Tüm satırlar tek bir menüyü kullanır; menü basılan butonun altında açılır.
const productMenu = document.getElementById("product-row-menu");
let menuButton = null;   // menüyü açan "..." butonu (menü kapalıyken null)

function closeProductMenu() {
    productMenu.hidden = true;
    if (menuButton) menuButton.setAttribute("aria-expanded", "false");
    menuButton = null;
}

function openProductMenu(button) {
    menuButton = button;
    button.setAttribute("aria-expanded", "true");
    productMenu.hidden = false;
    // Menü ekrana göre konumlanır: butonun altına; aşağıda yer yoksa üstüne
    const box = button.getBoundingClientRect();
    const menuHeight = productMenu.offsetHeight;
    const below = box.bottom + 4;
    productMenu.style.left = `${box.left}px`;
    productMenu.style.top = below + menuHeight > window.innerHeight
        ? `${box.top - menuHeight - 4}px`
        : `${below}px`;
    productMenu.querySelector("button").focus();
}

productRows.addEventListener("click", (event) => {
    const button = event.target.closest(".more-button");
    if (!button) return;
    const wasOpen = menuButton === button;
    closeProductMenu();   // aynı anda tek menü açık olsun
    if (!wasOpen) openProductMenu(button);
});

productMenu.addEventListener("click", (event) => {
    if (!menuButton) return;
    const product = productsById.get(Number(menuButton.closest(".product-line").dataset.id));
    if (event.target.closest(".menu-edit")) {
        closeProductMenu();
        openEditProductForm(product);
    } else if (event.target.closest(".menu-delete")) {
        closeProductMenu();
        deleteProduct(product);
    }
});

// Menünün dışına tıklanınca, Esc'e basılınca ya da sayfa kayınca menü kapanır
document.addEventListener("click", (event) => {
    if (menuButton && !event.target.closest("#product-row-menu, #product-rows .more-button")) {
        closeProductMenu();
    }
});

document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menuButton) {
        const button = menuButton;
        closeProductMenu();
        button.focus();
    }
});

window.addEventListener("scroll", () => { if (menuButton) closeProductMenu(); }, true);
window.addEventListener("resize", () => { if (menuButton) closeProductMenu(); });

// Sil: sorduktan sonra hemen veritabanından silinir (fotoğrafıyla birlikte)
async function deleteProduct(product) {
    if (!(await askConfirm(`"${product.name_tr}" ürünü silinecek. Emin misiniz?`))) return;
    try {
        await api(`/api/admin/products/${product.id}`, "DELETE");
    } catch (error) {
        alert("Ürün silinemedi: " + error.message);
    }
    loadProducts();   // başarılı da olsa başarısız da olsa tablo veritabanıyla aynı olsun
    notifyProductsChanged();
}

// ---------- Ürün formu (Ekle ve Düzenle aynı formu kullanır) ----------
const productDialog = document.getElementById("product-dialog");
const productDialogTitle = document.getElementById("product-dialog-title");
const productForm = document.getElementById("product-form");
const productFormError = document.getElementById("product-form-error");
const productCategorySelect = document.getElementById("product-category");
const productFormSaveButton = document.getElementById("product-form-save");

const photoInput = document.getElementById("product-photo");
const photoPreview = document.getElementById("product-photo-preview");
const photoPlaceholder = document.getElementById("product-photo-placeholder");
const photoRemoveButton = document.getElementById("product-photo-remove");

let editingProduct = null;      // null: yeni ürün ekleniyor; ürün: o ürün düzenleniyor
let keptPhotoPath = null;       // düzenlenen ürünün kayıtlı fotoğrafı (kaldırılırsa null)
let photoPreviewUrl = null;     // yeni seçilen fotoğrafın geçici adresi (işi bitince bırakılır)

// ---------- Fotoğraf ----------
// Kutuda gösterilecek fotoğraf: yeni seçilen dosya, yoksa ürünün kayıtlı fotoğrafı, o da yoksa boş
function updatePhotoBox() {
    if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    const file = photoInput.files[0];
    photoPreviewUrl = file ? URL.createObjectURL(file) : null;

    const src = photoPreviewUrl || keptPhotoPath;
    if (src) {
        photoPreview.src = src;
    } else {
        photoPreview.removeAttribute("src");
    }
    photoPreview.hidden = !src;
    photoPlaceholder.hidden = Boolean(src);
    photoRemoveButton.hidden = !src;
}

photoInput.addEventListener("change", () => {
    const file = photoInput.files[0];
    // accept="..." yalnızca seçim penceresini süzer; başka dosya yine seçilebilir
    if (file && !file.type.startsWith("image/")) {
        productFormError.textContent = "Lütfen bir fotoğraf dosyası seçin (JPG, PNG ya da WEBP).";
        photoInput.value = "";
    } else {
        productFormError.textContent = "";
    }
    updatePhotoBox();
});

// "Fotoğrafı kaldır": hem yeni seçilen dosyayı hem kayıtlı fotoğrafı kaldırır
// (kayıtlı fotoğraf ancak formdaki Kaydet'e basılınca silinir)
photoRemoveButton.addEventListener("click", () => {
    photoInput.value = "";
    keptPhotoPath = null;
    updatePhotoBox();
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
    productForm.reset();   // alanlar boş, kategori "Kategori seçin", aktiflik açık, dosya seçimi boş
    productFormError.textContent = "";
    editingProduct = null;
    keptPhotoPath = null;
    updatePhotoBox();
}

// "+ Ekle": formu boş haliyle aç
document.getElementById("product-add-button").addEventListener("click", () => {
    resetProductForm();
    productDialogTitle.textContent = "Ürün Ekle";
    productDialog.showModal();
    loadCategoryOptions();
});

// "Düzenle": aynı formu ürünün bilgileriyle doldurup aç. Formdaki Kaydet hemen veritabanına yazar.
async function openEditProductForm(product) {
    resetProductForm();
    editingProduct = product;
    keptPhotoPath = product.image_path;
    productDialogTitle.textContent = "Ürün Düzenle";
    productForm.name_tr.value = product.name_tr;
    productForm.name_en.value = product.name_en;
    productForm.price.value = product.price;
    productForm.description_tr.value = product.description_tr;
    productForm.description_en.value = product.description_en;
    productForm.is_active.checked = product.is_active;
    updatePhotoBox();
    productDialog.showModal();

    await loadCategoryOptions();
    // Kategoriler yüklenirken form kapatılıp başka bir ürün açılmış olabilir
    if (editingProduct === product) {
        productCategorySelect.value = product.category_id;
    }
}

// Çarpı ya da Esc: önce sor. Evet -> kapat (formdaki değişiklikler atılır), Hayır -> forma devam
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

// Kaydet: ekleme de düzenleme de hemen veritabanına kaydedilir.
// Boş zorunlu alanları tarayıcı zaten engelliyor (required).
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

    // Fotoğraf dosyası da gidebildiği için JSON değil FormData gönderilir
    const data = new FormData();
    data.append("name_tr", nameTr);
    data.append("name_en", nameEn);
    data.append("category_id", productForm.category_id.value);
    data.append("price", productForm.price.value.trim());
    data.append("description_tr", productForm.description_tr.value.trim());
    data.append("description_en", productForm.description_en.value.trim());
    data.append("is_active", productForm.is_active.checked ? "1" : "0");   // sağda (yeşil) = 1

    const file = photoInput.files[0];
    if (file) {
        data.append("photo", file);   // yeni fotoğraf (düzenlemede eskisinin yerine geçer)
    } else if (editingProduct && editingProduct.image_path && !keptPhotoPath) {
        data.append("remove_photo", "1");   // kayıtlı fotoğraf kaldırıldı
    }

    const request = editingProduct
        ? api(`/api/admin/products/${editingProduct.id}`, "PUT", data)
        : api("/api/admin/products", "POST", data);

    productFormSaveButton.disabled = true;
    try {
        await request;
        resetProductForm();
        productDialog.close();
        loadProducts();   // tablo veritabanındaki son hali göstersin
        notifyProductsChanged();
    } catch (error) {
        // Kaydedilmedi: form açık kalır, bilgiler silinmez, tekrar denenebilir
        productFormError.textContent = error.message;
    } finally {
        productFormSaveButton.disabled = false;
    }
});
