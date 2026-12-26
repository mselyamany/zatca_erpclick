/* Display-only fallback for Frappe builds that render some labels without __().
 * Never change a link, element ID, route, form field value, or server request.
 */
(function () {
    "use strict";
    const oldTitle = "ZK ERP Click";
    const newTitle = "Zatca ERPClick";
    const suffixes = [
        "", " Setting", " Settings", " Event Log", " Event Logs",
        " Success Log", " Success Logs", " Dashboard", " Setting List",
        " Event Log List", " Success Log List", " – ZATCA Phase 2 Wizard"
    ];
    const labels = Object.fromEntries(
        suffixes.map((suffix) => [oldTitle + suffix, newTitle + suffix])
    );
    const selectors = [
        ".sidebar-header", ".sidebar-item-label", ".header-title",
        ".workspace-title", ".workspace .ce-header", ".workspace .h4",
        ".workspace-page .ce-header", ".workspace-page .h4",
        ".page-head .title-text", ".page-title", ".page-head .breadcrumb",
        ".breadcrumb-item", ".desktop-icon-label", ".desktop-icon .label",
        ".desktop-app .app-title", ".app-title", ".app-name",
        ".about-app-name"
    ].join(", ");
    const has = (value) => Object.prototype.hasOwnProperty.call(labels, value);
    const replaceText = (value) => {
        const trimmed = value.trim();
        return has(trimmed) ? value.replace(trimmed, labels[trimmed]) : value;
    };
    const installMessages = () => {
        if (!window.frappe) return;
        window.frappe._messages = window.frappe._messages || {};
        Object.assign(window.frappe._messages, labels);
    };

    function refreshLabels() {
        installMessages();
        document.querySelectorAll(selectors).forEach((node) => {
            // Only text within known Desk title/label elements is touched.
            // Do not write to controls, editable areas, or stored form values.
            const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
            while (walker.nextNode()) {
                const text = walker.currentNode;
                if (!text.parentElement ||
                    text.parentElement.closest("input, textarea, select, [contenteditable='true']")) {
                    continue;
                }
                const updated = replaceText(text.nodeValue || "");
                if (updated !== text.nodeValue) text.nodeValue = updated;
            }
        });
        const [page, ...tail] = document.title.split(" | ");
        if (has(page.trim())) document.title = [replaceText(page), ...tail].join(" | ");
    }

    installMessages();
    function start() {
        refreshLabels();
        let pending = false;
        const schedule = () => {
            if (pending) return;
            pending = true;
            window.requestAnimationFrame(() => {
                pending = false;
                refreshLabels();
            });
        };
        const containsOldTitle = (node) =>
            (node.nodeType === Node.TEXT_NODE || node.nodeType === Node.ELEMENT_NODE) &&
            (node.textContent || "").includes(oldTitle);

        // Frappe builds its page and navigation dynamically: refresh only when
        // a changed or added node actually contains the previous display name.
        new MutationObserver((records) => {
            if (records.some((record) =>
                (record.type === "characterData" && containsOldTitle(record.target)) ||
                Array.from(record.addedNodes).some(containsOldTitle)
            )) schedule();
        }).observe(document.body, { childList: true, subtree: true, characterData: true });
    }
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start, { once: true });
    } else {
        start();
    }
})();
