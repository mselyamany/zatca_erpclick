(function () {
    const CREDIT_TEXT = "Click Business Solutions";
    const CREDIT_URL = "https://click-sys.net";
    // Click brand colour, adapted from the supplied logo.
    const CREDIT_STYLE =
        "font-weight:600;text-decoration:none;color:#4d34ef;";

    const src = (document.currentScript && document.currentScript.src) || "";
    const match = src.match(/\/assets\/([^/]+)\//);
    if (!match) return;

    // Isolate the About-screen branding for this customized distribution.
    window.zk_click_credit_apps = window.zk_click_credit_apps || new Set();
    window.zk_click_credit_apps.add(match[1]);
    if (window.zk_click_credit_started) return;
    window.zk_click_credit_started = true;

    function make_credit() {
        const credit = document.createElement("span");
        credit.className = "zk-click-credit";
        credit.innerHTML =
            ` <span class="text-muted">customized by</span> ` +
            `<a href="${CREDIT_URL}" target="_blank" rel="noopener noreferrer" style="${CREDIT_STYLE}">${CREDIT_TEXT}</a>`;
        // clicking the row copies the version; let the link open instead
        credit.querySelector("a").addEventListener("click", (e) => e.stopPropagation());
        return credit;
    }

    function add_credits() {
        const list = document.getElementById("about-app-versions");
        if (!list) return;

        window.zk_click_credit_apps.forEach((app) => {
            // Frappe v16 (newer): one row per app, title attribute "<app>: <version>"
            const row = list.querySelector(`.about-app-row[title^="${app}:"]`);
            if (row) {
                const name = row.querySelector(".about-app-name");
                if (name && !name.querySelector(".zk-click-credit")) name.appendChild(make_credit());
                return;
            }

            // Frappe v15 / early v16: one line per app, "<b>App Title:</b> vX (branch)"
            const versions = window.frappe && frappe.versions;
            const title = versions && versions[app] && versions[app].title;
            if (!title) return;
            list.querySelectorAll("p").forEach((p) => {
                const b = p.querySelector("b");
                if (b && b.textContent.trim() === `${title}:` && !p.querySelector(".zk-click-credit")) {
                    p.insertBefore(make_credit(), p.querySelector("br"));
                }
            });
        });
    }

    function start() {
        new MutationObserver(add_credits).observe(document.body, { childList: true, subtree: true });
        add_credits();
    }

    if (document.body) start();
    else document.addEventListener("DOMContentLoaded", start);
})();