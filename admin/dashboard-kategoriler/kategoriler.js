// Admin paneli - Kategoriler bölümü.
// Ortak fonksiyonlar (api, askConfirm, leaveChecks) dashboard.js'ten gelir;
// bu dosya ondan SONRA yüklenmelidir.
//
// Ekrandaki yapı: her kategori bir ".category-item" kutusudur. İçinde kategori satırı ve
// altında ok'a basınca açılan ürün listesi (".product-sublist") vardır.
// Kategoriler de ürünler de ".sortable-item"dır: aynı sürükle-bırak kodu ikisini de taşır.

// ---------- Kategori verisi ----------
// Veritabanındaki son hal (son yükleme ya da son Kaydet'ten sonra):
let savedOrder = [];             // kategori id'leri, kayıtlı sırasıyla
let savedById = new Map();       // id -> kategori
// Ekranda görünen hal (kaydedilmemiş düzenlemeler dahil):
const categoriesById = new Map();

// Kategorilerin ürünleri (veritabanındaki son hal):
let savedProductOrder = new Map();   // kategori id -> ürün id'leri, kayıtlı sırasıyla
let listedProducts = new Map();      // ürün id -> ürün
let productsLoaded = false;          // ürünler yüklenebildi mi

let savingChanges = false;       // kayıt sürerken yeni değişiklik yapılmasın

const rowsContainer = document.getElementById("category-rows");
const emptyMessage = document.getElementById("category-empty");
const rowTemplate = document.getElementById("category-row-template");
const subProductTemplate = document.getElementById("category-product-template");
const changesSaveButton = document.getElementById("category-order-save");

// Sürüklenebilir satırlar (bir kutunun yalnızca kendi satırları; iç içe olanlar sayılmaz)
function sortableItems(container) {
    return [...container.children].filter((el) => el.classList.contains("sortable-item"));
}

// Kategori kutuları, ekrandaki sırasıyla
function getRows() {
    return sortableItems(rowsContainer);
}

function currentOrder() {
    return getRows().map((item) => Number(item.dataset.id));
}

function productSublist(item) {
    return item.querySelector(":scope > .product-sublist");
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

    // Ürün sırası değişen kategoriler (yalnızca ürünleri bir kez açılmış olanlar değişebilir)
    const productOrders = [];
    for (const item of getRows()) {
        const list = productSublist(item);
        if (!list.dataset.built) continue;
        const categoryId = Number(item.dataset.id);
        const ids = sortableItems(list).map((row) => Number(row.dataset.id));
        const saved = savedProductOrder.get(categoryId) || [];
        if (ids.length !== saved.length || ids.some((id, index) => id !== saved[index])) {
            productOrders.push({ category_id: categoryId, ids });
        }
    }

    return { deletes, updates, order, orderChanged, productOrders };
}

function hasUnsavedChanges() {
    const { deletes, updates, orderChanged, productOrders } = pendingChanges();
    return deletes.length > 0 || updates.length > 0 || orderChanged || productOrders.length > 0;
}

// Sağ üstteki Kaydet: yalnızca kaydedilmemiş bir değişiklik varsa kullanılabilir.
// Değişiklik geri alınırsa (ör. satır eski yerine taşınırsa) yine kapanır.
function updateSaveButton() {
    changesSaveButton.disabled = savingChanges || !hasUnsavedChanges();
}

// Kategori satırındaki yazıları kategori verisiyle doldurur
function fillRow(item, category) {
    categoriesById.set(category.id, category);
    const row = item.querySelector(":scope > .category-row");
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
    const item = rowTemplate.content.firstElementChild.cloneNode(true);
    item.dataset.id = category.id;
    item.querySelector(".sort-order").textContent = category.sort_order;
    fillRow(item, category);
    return item;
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
    getRows().forEach((item, index) => {
        item.querySelector(".sort-order").textContent = index + 1;
    });
}

// ---------- Kategorinin ürünleri (ok'a basınca açılan liste) ----------
// Veritabanındaki ürünleri alır ve kategorilere göre ayırır (sunucu zaten sort_order'a göre sıralı verir)
async function fetchCategoryProducts() {
    const { products } = await api("/api/admin/products");
    listedProducts = new Map(products.map((p) => [p.id, p]));
    savedProductOrder = new Map();
    for (const product of products) {
        if (!savedProductOrder.has(product.category_id)) savedProductOrder.set(product.category_id, []);
        savedProductOrder.get(product.category_id).push(product.id);
    }
    productsLoaded = true;
}

// Bir ürün satırı: Türkçe adı, Türkçe açıklaması, fiyatı, aktifliği (hepsi textContent ile)
function buildSubProductRow(product) {
    const row = subProductTemplate.content.firstElementChild.cloneNode(true);
    row.dataset.id = product.id;
    row.querySelector(".product-name").textContent = product.name_tr;
    const description = row.querySelector(".product-description");
    description.textContent = product.description_tr || "—";
    description.title = product.description_tr;   // kesilen açıklamanın tamamı
    row.querySelector(".product-price").textContent = `${product.price} ₺`;
    const badge = row.querySelector(".status-badge");
    badge.textContent = product.is_active ? "Aktif" : "Pasif";
    badge.classList.toggle("active", product.is_active);
    badge.classList.toggle("passive", !product.is_active);
    return row;
}

// Listeyi verilen ürün sırasıyla (baştan) doldurur
function fillSublist(list, productIds) {
    const indicator = list.querySelector(":scope > .drop-indicator");
    const rows = productIds.map((id) => buildSubProductRow(listedProducts.get(id)));
    list.replaceChildren(indicator, ...rows);
    if (rows.length === 0) {
        const message = document.createElement("p");
        message.className = "table-message";
        message.textContent = "Bu kategoride ürün yok.";
        list.appendChild(message);
    }
    list.dataset.built = "1";
}

function isExpanded(item) {
    return item.querySelector(".expand-button").getAttribute("aria-expanded") === "true";
}

function setExpanded(item, expanded) {
    item.querySelector(".expand-button").setAttribute("aria-expanded", String(expanded));
    productSublist(item).hidden = !expanded;
}

// Ok'a basınca: ürünleri aç / kapat. Kapatınca sıra değişiklikleri kaybolmaz.
async function toggleProducts(item) {
    if (isExpanded(item)) {
        setExpanded(item, false);
        return;
    }
    const list = productSublist(item);
    if (!list.dataset.built) {
        if (!productsLoaded) {
            try {
                await fetchCategoryProducts();
            } catch (error) {
                alert("Ürünler yüklenemedi: " + error.message);
                return;
            }
        }
        fillSublist(list, savedProductOrder.get(Number(item.dataset.id)) || []);
    }
    setExpanded(item, true);
}

// Ürünler bölümünde ürün eklenip silinince açılmış listeler güncellenir.
// Ekranda bekleyen (kaydedilmemiş) sıra korunur: silinen ürün çıkar, yeni gelen en sona eklenir.
function refreshBuiltSublists() {
    for (const item of getRows()) {
        const list = productSublist(item);
        if (!list.dataset.built) continue;
        const fresh = savedProductOrder.get(Number(item.dataset.id)) || [];
        const freshSet = new Set(fresh);
        const kept = sortableItems(list).map((row) => Number(row.dataset.id)).filter((id) => freshSet.has(id));
        const keptSet = new Set(kept);
        fillSublist(list, [...kept, ...fresh.filter((id) => !keptSet.has(id))]);
    }
}

// ---------- Yükleme ----------
// Tabloyu verilen listeyle baştan çizer; bu liste artık "kayıtlı hal" olur.
// Açık olan kategorilerin ürünleri yeniden (kayıtlı sırasıyla) açılır.
function renderCategories(categories) {
    const expanded = new Set(getRows().filter(isExpanded).map((item) => Number(item.dataset.id)));
    getRows().forEach((item) => item.remove());
    categoriesById.clear();
    categories.forEach((category) => {
        const item = buildRow(category);
        rowsContainer.appendChild(item);
        if (expanded.has(category.id) && productsLoaded) {
            fillSublist(productSublist(item), savedProductOrder.get(category.id) || []);
            setExpanded(item, true);
        }
    });
    savedOrder = categories.map((c) => c.id);
    savedById = new Map(categories.map((c) => [c.id, { ...c }]));
    updateEmptyMessage();
    updateSaveButton();
}

// Veritabanından baştan yükler (kaydedilmemiş değişiklikler de böylece silinir)
async function loadCategories() {
    try {
        const [result] = await Promise.all([
            api("/api/admin/categories"),
            // Ürünler yüklenemezse kategoriler yine görünür; ok'a basınca tekrar denenir
            fetchCategoryProducts().catch(() => { productsLoaded = false; }),
        ]);
        renderCategories(result.categories);
    } catch (error) {
        showTableMessage("Kategoriler yüklenemedi: " + error.message, true);
    }
}

loadCategories();

// Ürünler bölümünde ürün eklenince / düzenlenince / silinince: ürün sayıları ve açılmış ürün
// listeleri yenilenir. Tablo baştan yüklenmez: kaydedilmemiş kategori değişiklikleri kaybolmasın.
document.addEventListener("products-changed", async () => {
    try {
        const [{ categories }] = await Promise.all([api("/api/admin/categories"), fetchCategoryProducts()]);
        for (const category of categories) {
            const shown = categoriesById.get(category.id);
            if (shown) shown.product_count = category.product_count;
            const saved = savedById.get(category.id);
            if (saved) saved.product_count = category.product_count;
            const item = rowsContainer.querySelector(`.category-item[data-id="${category.id}"]`);
            if (item) item.querySelector(".product-count").textContent = category.product_count;
        }
        refreshBuiltSublists();
        updateSaveButton();
    } catch {
        // Yenilenemezse eski haliyle kalır; sunucu yine de ürünü olan kategoriyi sildirmez
        // ve eski ürün listesiyle gelen sırayı kaydetmez
    }
});

// Ekranda bir şey değişti (sıra, düzenleme ya da silme). Veritabanına YAZILMAZ.
function changed() {
    renumberRows();
    updateEmptyMessage();
    updateSaveButton();
}

// ---------- Sağ üstteki Kaydet: tüm bekleyen değişiklikleri birlikte kaydet ----------
changesSaveButton.addEventListener("click", async () => {
    const { deletes, updates, order, productOrders } = pendingChanges();
    savingChanges = true;
    updateSaveButton();
    try {
        const result = await api("/api/admin/categories/changes", "POST",
            { deletes, updates, order, product_orders: productOrders });
        // Ürünlerin yeni sırası da okunur; okunamazsa açık listeler kapanır, tekrar açılınca yüklenir
        productsLoaded = false;
        await fetchCategoryProducts().catch(() => {});
        renderCategories(result.categories);   // veritabanının son hali
        if (productOrders.length > 0) {
            // Ürünler bölümündeki tablo da yeni sırayı göstersin
            document.dispatchEvent(new CustomEvent("product-order-saved"));
        }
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

// Çıkış Yap'a basılınca da aynı soru sorulsun (dashboard.js'teki çıkış bunu çağırır)
leaveChecks.push(confirmLeave);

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
        fillRow(rowsContainer.querySelector(`.category-item[data-id="${editingId}"]`), category);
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

// Sil: kategori ekrandan kalkar; veritabanından silinmesi sağ üstteki Kaydet ile olur
function deleteCategory(item) {
    const category = categoriesById.get(Number(item.dataset.id));
    // Şema, ürünü olan kategorinin silinmesine izin vermiyor: baştan uyar
    if (category.product_count > 0) {
        alert(`"${category.name_tr}" kategorisinde ${category.product_count} ürün var. ` +
              "Silmeden önce ürünleri silin ya da başka bir kategoriye taşıyın.");
        return;
    }
    item.remove();
    categoriesById.delete(category.id);
    changed();
}

rowsContainer.addEventListener("click", (event) => {
    const item = event.target.closest(".category-item");

    if (event.target.closest(".expand-button")) {
        toggleProducts(item);
        return;
    }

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

    if (event.target.closest(".menu-edit")) {
        closeRowMenus();
        openEditForm(Number(item.dataset.id));
    } else if (event.target.closest(".menu-delete")) {
        closeRowMenus();
        deleteCategory(item);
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

// ---------- Sürükle-bırak ile sıralama (kategoriler ve ürünler için ortak) ----------
// Bir satır yalnızca kendi kutusu içinde taşınır: kategori kategoriler arasında,
// ürün kendi kategorisinin ürünleri arasında.
let drag = null;   // sürükleme sürerken: { item, container, indicator, startY, startIndex, targetIndex }

// Sürüklenen satırın bırakılacağı yeri bul ve çizgiyi oraya koy
function updateDropTarget(pointerY) {
    const { container, indicator } = drag;
    const others = sortableItems(container).filter((el) => el !== drag.item);
    let index = others.findIndex((el) => {
        const box = el.getBoundingClientRect();
        return pointerY < box.top + box.height / 2;
    });
    if (index === -1) index = others.length;
    drag.targetIndex = index;

    // Yer değişmeyecekse çizgi gösterilmez
    if (index === drag.startIndex) {
        indicator.hidden = true;
        return;
    }
    const gap = parseFloat(getComputedStyle(container).rowGap) || 0;
    let top;
    if (index < others.length) {
        top = others[index].offsetTop - gap / 2;   // hedef satırın üst kenarı
    } else {
        const last = others[others.length - 1];
        top = last.offsetTop + last.offsetHeight + gap / 2;   // en sona
    }
    indicator.style.top = `${top - 1.5}px`;   // 3px'lik çizgiyi tam ortalamak için
    indicator.hidden = false;
}

// Satırı kendi kutusu içinde index'inci yere koyar (index: satır yerinden çıkarılmış haldeki sıra)
function moveItem(container, item, index) {
    const others = sortableItems(container).filter((el) => el !== item);
    if (index < others.length) {
        container.insertBefore(item, others[index]);
    } else {
        // Son ürünün arkasına (varsa "ürün yok" yazısının önüne değil, satırların sonuna)
        const last = others[others.length - 1];
        container.insertBefore(item, last ? last.nextSibling : null);
    }
}

rowsContainer.addEventListener("pointerdown", (event) => {
    const handle = event.target.closest(".drag-handle");
    if (!handle || event.button !== 0 || savingChanges || drag) return;
    event.preventDefault();
    closeRowMenus();

    const item = handle.closest(".sortable-item");
    const container = item.parentElement;
    handle.setPointerCapture(event.pointerId);   // imleç satırdan çıksa da olaylar gelmeye devam etsin
    const index = sortableItems(container).indexOf(item);
    drag = {
        item,
        container,
        indicator: container.querySelector(":scope > .drop-indicator"),
        startY: event.clientY,
        startIndex: index,
        targetIndex: index,
    };
    item.classList.add("dragging");
    document.body.classList.add("is-dragging");
});

rowsContainer.addEventListener("pointermove", (event) => {
    if (!drag) return;
    drag.item.style.transform = `translateY(${event.clientY - drag.startY}px)`;
    updateDropTarget(event.clientY);
});

function endDrag(event) {
    if (!drag) return;
    const { item, container, indicator, startIndex, targetIndex } = drag;
    drag = null;

    item.style.transform = "";
    item.classList.remove("dragging");
    document.body.classList.remove("is-dragging");
    indicator.hidden = true;

    if (event.type === "pointercancel" || targetIndex === startIndex) return;
    moveItem(container, item, targetIndex);
    changed();
}

rowsContainer.addEventListener("pointerup", endDrag);
rowsContainer.addEventListener("pointercancel", endDrag);

// Klavye: tutamaç seçiliyken ↑ / ↓ ile satırı kendi kutusu içinde bir yukarı / aşağı taşı
rowsContainer.addEventListener("keydown", (event) => {
    const handle = event.target.closest(".drag-handle");
    if (!handle || savingChanges || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return;
    event.preventDefault();

    const item = handle.closest(".sortable-item");
    const container = item.parentElement;
    const index = sortableItems(container).indexOf(item);
    const count = sortableItems(container).length;
    if (event.key === "ArrowUp" && index > 0) {
        moveItem(container, item, index - 1);
    } else if (event.key === "ArrowDown" && index < count - 1) {
        moveItem(container, item, index + 1);
    } else {
        return;
    }
    handle.focus();
    changed();
});
