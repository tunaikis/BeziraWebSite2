// ---------- Sunucuyla konuşma ----------
// JSON isteği gönderir; oturum düşmüşse giriş sayfasına döner.
async function api(url, method = "GET", body = undefined) {
    const options = { method, headers: {} };
    if (body !== undefined) {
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

// ---------- Kategori verisi ----------
// Veritabanındaki son hal (son yükleme ya da son Kaydet'ten sonra):
let savedOrder = [];             // kategori id'leri, kayıtlı sırasıyla
let savedById = new Map();       // id -> kategori
// Ekranda görünen hal (kaydedilmemiş düzenlemeler dahil):
const categoriesById = new Map();

let savingChanges = false;       // kayıt sürerken yeni değişiklik yapılmasın

const rowsContainer = document.getElementById("category-rows");
const dropIndicator = document.getElementById("drop-indicator");
const emptyMessage = document.getElementById("category-empty");
const rowTemplate = document.getElementById("category-row-template");
const changesSaveButton = document.getElementById("category-order-save");

function getRows() {
    return [...rowsContainer.querySelectorAll(".table-row")];
}

function currentOrder() {
    return getRows().map((row) => Number(row.dataset.id));
}

// Bekleyen değişiklikler: ekrandaki hal ile kayıtlı hal karşılaştırılarak bulunur
function pendingChanges() {
    const order = currentOrder();
    const onScreen = new Set(order);

    // Ekrandan kaldırılmış ama veritabanında duran kategoriler
    const deletes = savedOrder.filter((id) => !onScreen.has(id));

    // Adı ya da aktifliği değişmiş kategoriler
    const updates = order
        .map((id) => categoriesById.get(id))
        .filter((c) => {
            const saved = savedById.get(c.id);
            return c.name_tr !== saved.name_tr || c.name_en !== saved.name_en || c.is_active !== saved.is_active;
        })
        .map((c) => ({ id: c.id, name_tr: c.name_tr, name_en: c.name_en, is_active: c.is_active }));

    // Sıra: silinenler çıkarıldıktan sonra kalanların sırası değişti mi?
    const savedRemaining = savedOrder.filter((id) => onScreen.has(id));
    const orderChanged = order.some((id, index) => id !== savedRemaining[index]);

    return { deletes, updates, order, orderChanged };
}

function hasUnsavedChanges() {
    const { deletes, updates, orderChanged } = pendingChanges();
    return deletes.length > 0 || updates.length > 0 || orderChanged;
}

// Sağ üstteki Kaydet: yalnızca kaydedilmemiş bir değişiklik varsa kullanılabilir.
// Değişiklik geri alınırsa (ör. satır eski yerine taşınırsa) yine kapanır.
function updateSaveButton() {
    changesSaveButton.disabled = savingChanges || !hasUnsavedChanges();
}

// Satırdaki yazıları kategori verisiyle doldurur
function fillRow(row, category) {
    categoriesById.set(category.id, category);
    // textContent kullanılıyor: kategori adı HTML olarak yorumlanmaz (XSS'e karşı güvenli)
    row.querySelector(".name-tr").textContent = category.name_tr;
    row.querySelector(".name-en").textContent = category.name_en;
    row.querySelector(".product-count").textContent = category.product_count;
    const badge = row.querySelector(".status-badge");
    badge.textContent = category.is_active ? "Aktif" : "Pasif";
    badge.classList.toggle("active", category.is_active);
    badge.classList.toggle("passive", !category.is_active);
}

function buildRow(category) {
    const row = rowTemplate.content.firstElementChild.cloneNode(true);
    row.dataset.id = category.id;
    row.querySelector(".sort-order").textContent = category.sort_order;
    fillRow(row, category);
    return row;
}

function showTableMessage(text, isError = false) {
    emptyMessage.textContent = text;
    emptyMessage.classList.toggle("error", isError);
    emptyMessage.hidden = false;
}

function updateEmptyMessage() {
    if (getRows().length === 0) {
        showTableMessage("Henüz kategori eklenmedi.");
    } else {
        emptyMessage.hidden = true;
    }
}

// Sıra numaralarını ekrandaki düzene göre yeniden yaz (1, 2, 3...)
function renumberRows() {
    getRows().forEach((row, index) => {
        row.querySelector(".sort-order").textContent = index + 1;
    });
}

// Tabloyu verilen listeyle baştan çizer; bu liste artık "kayıtlı hal" olur
function renderCategories(categories) {
    getRows().forEach((row) => row.remove());
    categoriesById.clear();
    categories.forEach((category) => rowsContainer.appendChild(buildRow(category)));
    savedOrder = categories.map((c) => c.id);
    savedById = new Map(categories.map((c) => [c.id, { ...c }]));
    updateEmptyMessage();
    updateSaveButton();
}

// Veritabanından baştan yükler (kaydedilmemiş değişiklikler de böylece silinir)
async function loadCategories() {
    try {
        const result = await api("/api/admin/categories");
        renderCategories(result.categories);
    } catch (error) {
        showTableMessage("Kategoriler yüklenemedi: " + error.message, true);
    }
}

loadCategories();

// Ekranda bir şey değişti (sıra, düzenleme ya da silme). Veritabanına YAZILMAZ.
function changed() {
    renumberRows();
    updateEmptyMessage();
    updateSaveButton();
}

// ---------- Sağ üstteki Kaydet: tüm bekleyen değişiklikleri birlikte kaydet ----------
changesSaveButton.addEventListener("click", async () => {
    const { deletes, updates, order } = pendingChanges();
    savingChanges = true;
    updateSaveButton();
    try {
        const result = await api("/api/admin/categories/changes", "POST", { deletes, updates, order });
        renderCategories(result.categories);   // veritabanının son hali
    } catch (error) {
        // Hiçbir şey kaydedilmedi; değişiklikler ekranda kalır, tekrar denenebilir
        alert("Değişiklikler kaydedilemedi: " + error.message);
    } finally {
        savingChanges = false;
        updateSaveButton();
    }
});

// ---------- Kaydedilmemiş değişikliklerle sayfadan çıkma ----------
const UNSAVED_MESSAGE = "Yaptığınız değişiklikler kaydedilmedi. Çıkmak istiyor musunuz?";

// Kaydedilmemiş değişiklik varsa sorar. true: çıkılabilir (değişiklikler silindi), false: kal.
async function confirmLeave() {
    if (!hasUnsavedChanges()) return true;
    if (!(await askConfirm(UNSAVED_MESSAGE))) return false;
    await loadCategories();   // Evet: değişiklikleri at, veritabanındaki hale dön
    return true;
}

// Soldaki menüden başka bir bölüme geçerken
document.querySelectorAll(".sidebar-menu a").forEach((link) => {
    link.addEventListener("click", async (event) => {
        if (!hasUnsavedChanges() || link.hash === "#kategoriler") return;
        event.preventDefault();
        if (await confirmLeave()) {
            window.location.hash = link.hash;
        }
    });
});

// Tarayıcının geri/ileri tuşlarıyla Kategoriler'den çıkılırsa
window.addEventListener("hashchange", async (event) => {
    if (!hasUnsavedChanges() || new URL(event.oldURL).hash !== "#kategoriler") return;
    const target = window.location.hash;
    window.location.hash = "#kategoriler";   // sorunun cevabına kadar Kategoriler'de kal
    if (await confirmLeave()) {
        window.location.hash = target;
    }
});

// Sekmeyi kapatırken / sayfayı yenilerken: tarayıcının kendi uyarısı çıkar
// (bu uyarının yazısını tarayıcı belirler, değiştirilemez)
window.addEventListener("beforeunload", (event) => {
    if (hasUnsavedChanges()) {
        event.preventDefault();
        event.returnValue = "";
    }
});

// ---------- Çıkış ----------
const logoutButton = document.getElementById("logout-button");

logoutButton.addEventListener("click", async () => {
    if (!(await confirmLeave())) return;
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

// ---------- Kategori formu (Ekle ve Düzenle aynı formu kullanır) ----------
const categoryDialog = document.getElementById("category-dialog");
const categoryDialogTitle = document.getElementById("category-dialog-title");
const categoryForm = document.getElementById("category-form");
const formError = document.getElementById("category-form-error");
const formSubmitButton = document.getElementById("category-save");

let editingId = null;   // null: yeni kategori ekleniyor, sayı: o kategori düzenleniyor

function resetCategoryForm() {
    categoryForm.reset();   // isimler boş, aktiflik açık (varsayılan)
    formError.textContent = "";
    editingId = null;
}

// "+ Ekle": formu boş haliyle aç. Ekleme, formdaki Kaydet ile hemen veritabanına yazılır.
document.getElementById("category-add-button").addEventListener("click", () => {
    resetCategoryForm();
    categoryDialogTitle.textContent = "Kategori Ekle";
    formSubmitButton.textContent = "Kaydet";
    categoryDialog.showModal();
});

// "Düzenle": aynı formu kategorinin (ekrandaki) bilgileriyle doldurup aç.
// Formdaki buton değişikliği yalnızca ekrana uygular; veritabanına sağ üstteki Kaydet yazar.
function openEditForm(categoryId) {
    const category = categoriesById.get(categoryId);
    resetCategoryForm();
    editingId = categoryId;
    categoryDialogTitle.textContent = "Kategori Düzenle";
    formSubmitButton.textContent = "Uygula";
    categoryForm.name_tr.value = category.name_tr;
    categoryForm.name_en.value = category.name_en;
    categoryForm.is_active.checked = category.is_active;
    categoryDialog.showModal();
}

// Çarpı ya da Esc: önce sor. Evet -> kapat (bu formdaki değişiklikler atılır), Hayır -> forma devam
async function askCloseCategoryForm() {
    if (await askConfirm("Yaptığınız değişiklikler silinecek.")) {
        resetCategoryForm();
        categoryDialog.close();
    }
}

document.getElementById("category-close").addEventListener("click", askCloseCategoryForm);

categoryDialog.addEventListener("cancel", (event) => {
    event.preventDefault();   // Esc uyarı sormadan kapatmasın
    askCloseCategoryForm();
});

categoryForm.addEventListener("submit", async (event) => {
    event.preventDefault();   // boş alanları tarayıcı zaten engelliyor (required)
    formError.textContent = "";

    const values = {
        name_tr: categoryForm.name_tr.value.trim(),
        name_en: categoryForm.name_en.value.trim(),
        is_active: categoryForm.is_active.checked,   // sağda (yeşil) = true, solda (kırmızı) = false
    };
    // Sadece boşluktan oluşan adlar "required"ı geçer; burada yakalanır
    if (!values.name_tr || !values.name_en) {
        formError.textContent = "Kategori adları boş olamaz.";
        return;
    }

    // Düzenle: yalnızca ekrana uygula, kayıt sağ üstteki Kaydet ile
    if (editingId !== null) {
        const category = { ...categoriesById.get(editingId), ...values };
        fillRow(rowsContainer.querySelector(`.table-row[data-id="${editingId}"]`), category);
        resetCategoryForm();
        categoryDialog.close();
        changed();
        return;
    }

    // Ekle: hemen veritabanına kaydedilir
    formSubmitButton.disabled = true;
    try {
        const result = await api("/api/admin/categories", "POST", values);
        // Sunucu yeni kategoriyi en sona koydu: ekranda da kayıtlı halde de en sona ekle.
        // Böylece bekleyen diğer değişiklikler korunur.
        rowsContainer.appendChild(buildRow(result.category));
        savedOrder.push(result.category.id);
        savedById.set(result.category.id, { ...result.category });
        resetCategoryForm();
        categoryDialog.close();
        changed();
    } catch (error) {
        formError.textContent = error.message;
    } finally {
        formSubmitButton.disabled = false;
    }
});

// ---------- "..." menüsü: Düzenle / Sil ----------
function closeRowMenus() {
    rowsContainer.querySelectorAll(".row-menu").forEach((menu) => { menu.hidden = true; });
    rowsContainer.querySelectorAll(".more-button").forEach((button) => {
        button.setAttribute("aria-expanded", "false");
    });
}

// Sil: satır ekrandan kalkar; veritabanından silinmesi sağ üstteki Kaydet ile olur
function deleteCategory(row) {
    const category = categoriesById.get(Number(row.dataset.id));
    // Şema, ürünü olan kategorinin silinmesine izin vermiyor: baştan uyar
    if (category.product_count > 0) {
        alert(`"${category.name_tr}" kategorisinde ${category.product_count} ürün var. ` +
              "Silmeden önce ürünleri silin ya da başka bir kategoriye taşıyın.");
        return;
    }
    row.remove();
    categoriesById.delete(category.id);
    changed();
}

rowsContainer.addEventListener("click", (event) => {
    const moreButton = event.target.closest(".more-button");
    if (moreButton) {
        const menu = moreButton.nextElementSibling;
        const wasOpen = !menu.hidden;
        closeRowMenus();   // aynı anda tek menü açık olsun
        if (!wasOpen && !savingChanges) {
            menu.hidden = false;
            moreButton.setAttribute("aria-expanded", "true");
            menu.querySelector("button").focus();
        }
        return;
    }

    const row = event.target.closest(".table-row");
    if (event.target.closest(".menu-edit")) {
        closeRowMenus();
        openEditForm(Number(row.dataset.id));
    } else if (event.target.closest(".menu-delete")) {
        closeRowMenus();
        deleteCategory(row);
    }
});

// Menünün dışına tıklanınca ya da Esc'e basılınca menü kapanır
document.addEventListener("click", (event) => {
    if (!event.target.closest(".cell-actions")) closeRowMenus();
});

document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && rowsContainer.querySelector(".row-menu:not([hidden])")) {
        closeRowMenus();
    }
});

// ---------- Sürükle-bırak ile sıralama ----------
let drag = null;   // sürükleme sürerken: { row, startY, startIndex, targetIndex }

// Sürüklenen satırın bırakılacağı yeri bul ve çizgiyi oraya koy
function updateDropTarget(pointerY) {
    const others = getRows().filter((row) => row !== drag.row);
    let index = others.findIndex((row) => {
        const box = row.getBoundingClientRect();
        return pointerY < box.top + box.height / 2;
    });
    if (index === -1) index = others.length;
    drag.targetIndex = index;

    // Yer değişmeyecekse çizgi gösterilmez
    if (index === drag.startIndex) {
        dropIndicator.hidden = true;
        return;
    }
    const gap = parseFloat(getComputedStyle(rowsContainer).rowGap) || 0;
    let top;
    if (index < others.length) {
        top = others[index].offsetTop - gap / 2;   // hedef satırın üst kenarı
    } else {
        const last = others[others.length - 1];
        top = last.offsetTop + last.offsetHeight + gap / 2;   // en sona
    }
    dropIndicator.style.top = `${top - 1.5}px`;   // 3px'lik çizgiyi tam ortalamak için
    dropIndicator.hidden = false;
}

rowsContainer.addEventListener("pointerdown", (event) => {
    const handle = event.target.closest(".drag-handle");
    if (!handle || event.button !== 0 || savingChanges || drag) return;
    event.preventDefault();
    closeRowMenus();

    const row = handle.closest(".table-row");
    handle.setPointerCapture(event.pointerId);   // imleç satırdan çıksa da olaylar gelmeye devam etsin
    const index = getRows().indexOf(row);
    drag = { row, startY: event.clientY, startIndex: index, targetIndex: index };
    row.classList.add("dragging");
    document.body.classList.add("is-dragging");
});

rowsContainer.addEventListener("pointermove", (event) => {
    if (!drag) return;
    drag.row.style.transform = `translateY(${event.clientY - drag.startY}px)`;
    updateDropTarget(event.clientY);
});

function endDrag(event) {
    if (!drag) return;
    const { row, startIndex, targetIndex } = drag;
    drag = null;

    row.style.transform = "";
    row.classList.remove("dragging");
    document.body.classList.remove("is-dragging");
    dropIndicator.hidden = true;

    if (event.type === "pointercancel" || targetIndex === startIndex) return;

    const others = getRows().filter((r) => r !== row);
    if (targetIndex < others.length) {
        rowsContainer.insertBefore(row, others[targetIndex]);
    } else {
        rowsContainer.appendChild(row);
    }
    changed();
}

rowsContainer.addEventListener("pointerup", endDrag);
rowsContainer.addEventListener("pointercancel", endDrag);

// Klavye: tutamaç seçiliyken ↑ / ↓ ile satırı bir yukarı / aşağı taşı
rowsContainer.addEventListener("keydown", (event) => {
    const handle = event.target.closest(".drag-handle");
    if (!handle || savingChanges || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return;
    event.preventDefault();

    const row = handle.closest(".table-row");
    const rows = getRows();
    const index = rows.indexOf(row);
    if (event.key === "ArrowUp" && index > 0) {
        rowsContainer.insertBefore(row, rows[index - 1]);
    } else if (event.key === "ArrowDown" && index < rows.length - 1) {
        rowsContainer.insertBefore(rows[index + 1], row);
    } else {
        return;
    }
    handle.focus();
    changed();
});
