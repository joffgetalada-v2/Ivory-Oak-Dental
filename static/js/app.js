/* Ivory & Oak Dental: progressive enhancement for the public site and the staff dashboard.
   Every page works without JavaScript; this file only makes it nicer. */
(function () {
  "use strict";

  /* ------------------------------------------------------------------
     Helpers
     ------------------------------------------------------------------ */

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  var ICONS = {
    check: '<path d="M20 6 9 17l-5-5"/>',
    "check-circle": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    alert: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "log-in": '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><path d="m10 17 5-5-5-5"/><path d="M15 12H3"/>',
    plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>'
  };

  function icon(name, size) {
    size = size || 16;
    return '<svg class="icon" width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" focusable="false" aria-hidden="true">' +
      (ICONS[name] || "") + "</svg>";
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function debounce(fn, wait) {
    var timer;
    return function () {
      var args = arguments, ctx = this;
      clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(ctx, args); }, wait);
    };
  }

  function csrfToken() {
    var meta = $('meta[name="csrf-token"]');
    if (meta && meta.content && meta.content !== "NOTPROVIDED") return meta.content;
    var input = $('input[name="csrfmiddlewaretoken"]');
    if (input) return input.value;
    var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function toMinutes(hm) {
    var parts = String(hm || "").split(":");
    if (parts.length < 2) return null;
    var h = parseInt(parts[0], 10), m = parseInt(parts[1], 10);
    return isNaN(h) || isNaN(m) ? null : h * 60 + m;
  }

  function fromMinutes(total) {
    var h = Math.floor(total / 60), m = total % 60;
    return (h < 10 ? "0" : "") + h + ":" + (m < 10 ? "0" : "") + m;
  }

  function timeLabel(total) {
    var h = Math.floor(total / 60), m = total % 60;
    var suffix = h >= 12 ? "PM" : "AM";
    var h12 = h % 12 === 0 ? 12 : h % 12;
    return h12 + ":" + (m < 10 ? "0" : "") + m + " " + suffix;
  }

  function getJSON(url, signal) {
    return fetch(url, {
      headers: { Accept: "application/json", "X-Requested-With": "fetch" },
      credentials: "same-origin",
      signal: signal
    }).then(function (res) {
      if (!res.ok) throw new Error("Request failed (" + res.status + ")");
      return res.json();
    });
  }

  /* ------------------------------------------------------------------
     Toasts
     ------------------------------------------------------------------ */

  var toastRegion = $("#toast-region");

  function dismissToast(toast) {
    if (!toast || toast.classList.contains("is-leaving")) return;
    toast.classList.add("is-leaving");
    setTimeout(function () { toast.remove(); }, 260);
  }

  function scheduleDismiss(toast) {
    var isError = toast.classList.contains("toast-error") || toast.classList.contains("toast-warning");
    var timer = setTimeout(function () { dismissToast(toast); }, isError ? 9000 : 5500);
    toast.addEventListener("mouseenter", function () { clearTimeout(timer); }, { once: true });
  }

  function toast(message, kind) {
    kind = kind || "success";
    if (!toastRegion) {
      toastRegion = document.createElement("div");
      toastRegion.className = "toast-region";
      toastRegion.id = "toast-region";
      toastRegion.setAttribute("aria-live", "polite");
      document.body.appendChild(toastRegion);
    }
    var el = document.createElement("div");
    el.className = "toast toast-" + kind;
    el.setAttribute("role", kind === "error" ? "alert" : "status");
    var iconName = kind === "success" ? "check-circle" : kind === "error" || kind === "warning" ? "alert" : "info";
    el.innerHTML = '<span class="toast-icon">' + icon(iconName, 18) + "</span><p>" + escapeHtml(message) + "</p>" +
      '<button type="button" class="toast-close" aria-label="Dismiss notification" data-toast-close>' + icon("x", 16) + "</button>";
    toastRegion.appendChild(el);
    scheduleDismiss(el);
    return el;
  }

  $$(".toast").forEach(scheduleDismiss);

  document.addEventListener("click", function (e) {
    var close = e.target.closest("[data-toast-close]");
    if (close) dismissToast(close.closest(".toast"));
  });

  /* ------------------------------------------------------------------
     Confirm dialog
     ------------------------------------------------------------------ */

  var dialog = $("#confirm-dialog");

  function confirmAction(opts) {
    opts = opts || {};
    var text = opts.text || "This can't be undone.";
    if (!dialog || typeof dialog.showModal !== "function") {
      return Promise.resolve(window.confirm((opts.title ? opts.title + "\n\n" : "") + text));
    }
    $("[data-confirm-title]", dialog).textContent = opts.title || "Are you sure?";
    $("[data-confirm-text]", dialog).textContent = text;
    $("[data-confirm-ok]", dialog).textContent = opts.ok || "Confirm";
    dialog.returnValue = "";
    dialog.showModal();
    $("[data-confirm-ok]", dialog).focus();
    return new Promise(function (resolve) {
      dialog.addEventListener("close", function () { resolve(dialog.returnValue === "confirm"); }, { once: true });
    });
  }

  if (dialog) {
    dialog.addEventListener("click", function (e) {
      if (e.target === dialog) dialog.close("cancel"); // click on the backdrop
    });
  }

  function confirmOptions(el) {
    return { title: el.getAttribute("data-confirm-title"), text: el.getAttribute("data-confirm"), ok: el.getAttribute("data-confirm-ok") };
  }

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.matches("form[data-confirm]")) return;
    if (form.dataset.confirmed === "1") { delete form.dataset.confirmed; return; }
    e.preventDefault();
    var submitter = e.submitter || null;
    confirmAction(confirmOptions(form)).then(function (ok) {
      if (!ok) return;
      form.dataset.confirmed = "1";
      if (typeof form.requestSubmit === "function") form.requestSubmit(submitter && submitter.form === form ? submitter : undefined);
      else form.submit();
    });
  });

  /* ------------------------------------------------------------------
     Navigation: public menu, dashboard sidebar, "/" search hotkey
     ------------------------------------------------------------------ */

  var navToggle = $("[data-nav-toggle]");
  var siteNav = $("#site-nav");

  function setNav(open) {
    if (!navToggle || !siteNav) return;
    siteNav.classList.toggle("is-open", open);
    navToggle.setAttribute("aria-expanded", open ? "true" : "false");
  }

  if (navToggle && siteNav) {
    navToggle.addEventListener("click", function () { setNav(!siteNav.classList.contains("is-open")); });
    siteNav.addEventListener("click", function (e) { if (e.target.closest("a")) setNav(false); });
    document.addEventListener("click", function (e) {
      if (siteNav.classList.contains("is-open") && !e.target.closest("#site-nav") && !e.target.closest("[data-nav-toggle]")) setNav(false);
    });
  }

  var sidebar = $("[data-sidebar]");

  function setSidebar(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    var opener = $("[data-sidebar-open]");
    if (opener) opener.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) {
      var close = $(".sidebar-close", sidebar);
      if (close) close.focus();
    } else if (opener && sidebar.contains(document.activeElement)) {
      opener.focus();
    }
  }

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-sidebar-open]")) setSidebar(true);
    else if (e.target.closest("[data-sidebar-close]")) setSidebar(false);
  });

  function isTyping(el) {
    return el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      if (siteNav && siteNav.classList.contains("is-open")) { setNav(false); navToggle.focus(); }
      if (sidebar && sidebar.classList.contains("is-open")) setSidebar(false);
      $$("details.menu[open]").forEach(function (d) { d.open = false; });
      return;
    }
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !isTyping(document.activeElement)) {
      var target = $('[data-hotkey="/"]');
      if (target) { e.preventDefault(); target.focus(); target.select(); }
    }
  });

  // Row menus (<details class="menu">): pin the popup to the viewport so scrollable tables
  // can't clip it, flip it upwards near the bottom edge, and close it on outside clicks.
  function closeMenus(except) {
    $$("details.menu[open]").forEach(function (menu) { if (menu !== except) menu.open = false; });
  }

  document.addEventListener("toggle", function (e) {
    var menu = e.target;
    if (!menu.matches || !menu.matches("details.menu") || !menu.open) return;
    closeMenus(menu);
    var pop = $(".menu-pop", menu);
    var r = $("summary", menu).getBoundingClientRect();
    var viewportW = document.documentElement.clientWidth;
    pop.style.position = "fixed";
    pop.style.left = "auto";
    pop.style.right = Math.max(8, viewportW - r.right) + "px";
    var h = pop.offsetHeight;
    pop.style.top = (r.bottom + 6 + h > window.innerHeight - 8 ? Math.max(8, r.top - 6 - h) : r.bottom + 6) + "px";
  }, true);

  document.addEventListener("click", function (e) {
    $$("details.menu[open]").forEach(function (menu) {
      if (!menu.contains(e.target)) menu.open = false;
    });
  });
  window.addEventListener("scroll", function () { closeMenus(); }, { passive: true });
  window.addEventListener("resize", function () { closeMenus(); });

  /* ------------------------------------------------------------------
     Small utilities: autosubmit, copy to clipboard
     ------------------------------------------------------------------ */

  document.addEventListener("change", function (e) {
    var form = e.target.closest("form[data-autosubmit]");
    if (!form) return;
    if (typeof form.requestSubmit === "function") form.requestSubmit();
    else form.submit();
  });

  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-copy]");
    if (!btn) return;
    var scope = btn.closest(".ref-box") || btn.parentElement;
    var source = $("[data-copy-source]", scope);
    if (!source) return;
    var text = source.textContent.trim();
    var done = function () {
      var original = btn.innerHTML;
      btn.innerHTML = icon("check", 15) + " Copied";
      setTimeout(function () { btn.innerHTML = original; }, 1800);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, function () { toast("Copy failed. Select the reference and copy it manually.", "error"); });
    } else {
      var range = document.createRange();
      range.selectNodeContents(source);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      try { document.execCommand("copy"); done(); } catch (err) { /* selection stays highlighted for manual copy */ }
    }
  });

  /* ------------------------------------------------------------------
     Live search / filter forms (patients, appointments)
     ------------------------------------------------------------------ */

  $$("form[data-live-form]").forEach(function (form) {
    var target = $(form.getAttribute("data-live-target"));
    if (!target) return;
    var controller = null;
    var basePath = form.getAttribute("action") || window.location.pathname;

    function cleanParams(params) {
      var out = new URLSearchParams();
      params.forEach(function (value, key) {
        if (value !== "" && key !== "partial") out.append(key, value);
      });
      return out;
    }

    function load(params, opts) {
      opts = opts || {};
      var query = cleanParams(params);
      var fetchParams = new URLSearchParams(query);
      fetchParams.set("partial", "1");
      if (controller) controller.abort();
      controller = new AbortController();
      target.classList.add("is-loading");
      target.setAttribute("aria-busy", "true");
      fetch(basePath + "?" + fetchParams.toString(), {
        headers: { "X-Requested-With": "fetch" },
        credentials: "same-origin",
        signal: controller.signal
      })
        .then(function (res) {
          if (!res.ok) throw new Error("HTTP " + res.status);
          return res.text();
        })
        .then(function (html) {
          target.innerHTML = html;
          var qs = query.toString();
          history.replaceState(null, "", basePath + (qs ? "?" + qs : ""));
          var exportLink = $("[data-export-link]");
          if (exportLink) {
            var exportParams = new URLSearchParams(query);
            exportParams.delete("page");
            var exportBase = exportLink.getAttribute("href").split("?")[0];
            var eqs = exportParams.toString();
            exportLink.setAttribute("href", exportBase + (eqs ? "?" + eqs : ""));
          }
          if (opts.scroll) {
            var top = form.getBoundingClientRect().top + window.scrollY - 90;
            if (window.scrollY > top) window.scrollTo({ top: top, behavior: "smooth" });
          }
        })
        .catch(function (err) {
          if (err.name !== "AbortError") toast("Couldn't refresh the list. Please try again.", "error");
        })
        .finally(function () {
          target.classList.remove("is-loading");
          target.removeAttribute("aria-busy");
        });
    }

    function formParams() {
      var params = new URLSearchParams(new FormData(form));
      params.delete("page");
      return params;
    }

    var loadDebounced = debounce(function () { load(formParams()); }, 260);

    form.addEventListener("input", function (e) {
      if (e.target.matches("[data-live-input]")) loadDebounced();
    });
    form.addEventListener("change", function (e) {
      if (!e.target.matches("[data-live-input]")) load(formParams());
    });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      load(formParams());
    });
    target.addEventListener("click", function (e) {
      var link = e.target.closest("a[data-live-link]");
      if (!link || e.metaKey || e.ctrlKey || e.shiftKey) return;
      e.preventDefault();
      var url = new URL(link.href, window.location.href);
      load(url.searchParams, { scroll: true });
    });
  });

  /* ------------------------------------------------------------------
     Appointment status: one-click actions (confirm, check in, complete)
     ------------------------------------------------------------------ */

  var NEXT_ACTIONS = {
    pending: [{ status: "confirmed", label: "Confirm", icon: "check", cls: "btn-soft" }],
    confirmed: [
      { status: "checked_in", label: "Check in", icon: "log-in", cls: "btn-soft" },
      { status: "no_show", label: "No-show", cls: "btn-ghost", full: true }
    ],
    checked_in: [{ status: "completed", label: "Complete", icon: "check-circle", cls: "btn-soft" }]
  };

  function renderQuickActions(container, status) {
    var compact = container.hasAttribute("data-compact");
    container.innerHTML = (NEXT_ACTIONS[status] || [])
      .filter(function (a) { return !(a.full && compact); })
      .map(function (a) {
        return '<button class="btn ' + a.cls + ' btn-xs" type="button" data-set-status="' + a.status + '">' +
          (a.icon ? icon(a.icon, 14) + " " : "") + a.label + "</button>";
      })
      .join("");
  }

  function updateBadge(scope, data) {
    if (!scope) return;
    $$("[data-status-badge]", scope).forEach(function (badge) {
      badge.className = "badge tone-" + data.tone + " is-updated";
      badge.innerHTML = '<span class="badge-dot" aria-hidden="true"></span>' + escapeHtml(data.label);
    });
  }

  function bumpPendingCount(delta) {
    var badge = $(".nav-badge");
    if (!badge) return;
    var next = (parseInt(badge.textContent, 10) || 0) + delta;
    if (next <= 0) badge.remove();
    else { badge.textContent = next; badge.title = next + " awaiting confirmation"; }
  }

  document.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-set-status]");
    if (!btn) return;
    var container = btn.closest("[data-quick-actions]");
    var url = btn.getAttribute("data-url") || (container && container.getAttribute("data-url"));
    if (!url) return;
    e.preventDefault();
    var status = btn.getAttribute("data-set-status");
    var scope = btn.closest("[data-appointment]");
    var wasPending = !!(scope && $(".tone-amber[data-status-badge]", scope));

    var go = function () {
      var buttons = container ? $$("button", container) : $$("button[data-set-status]", scope || btn.parentElement);
      buttons.forEach(function (b) { b.disabled = true; });
      btn.classList.add("is-loading");
      var body = new URLSearchParams();
      body.set("status", status);
      fetch(url, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken(),
          "X-Requested-With": "fetch",
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded"
        },
        credentials: "same-origin",
        body: body.toString()
      })
        .then(function (res) {
          return res.json().catch(function () { return { ok: false, message: "Something went wrong (" + res.status + ")." }; });
        })
        .then(function (data) {
          if (!data.ok) {
            toast(data.message || "That didn't work.", "error");
            buttons.forEach(function (b) { b.disabled = false; });
            btn.classList.remove("is-loading");
            return;
          }
          updateBadge(scope, data);
          if (wasPending && data.status !== "pending") bumpPendingCount(-1);
          if (container) {
            renderQuickActions(container, data.status);
          } else if (scope) {
            // "Needs confirmation" list on the overview: the request is handled, so retire the row.
            buttons.forEach(function (b) { b.remove(); });
            scope.classList.add("is-resolved");
          }
          if (scope && scope.classList.contains("schedule-item")) {
            scope.classList.toggle("is-done", data.status === "completed" || data.status === "no_show");
          }
          toast(data.message, "success");
        })
        .catch(function () {
          toast("Network error. The status was not changed.", "error");
          buttons.forEach(function (b) { b.disabled = false; });
          btn.classList.remove("is-loading");
        });
    };

    if (btn.hasAttribute("data-confirm")) {
      confirmAction(confirmOptions(btn)).then(function (ok) { if (ok) go(); });
    } else {
      go();
    }
  });

  /* ------------------------------------------------------------------
     Slot rendering shared by the public wizard and the staff form
     ------------------------------------------------------------------ */

  function groupSlots(slots) {
    var groups = [
      { title: "Morning", icon: "sun", items: [] },
      { title: "Afternoon", icon: "sun", items: [] },
      { title: "Evening", icon: "clock", items: [] }
    ];
    slots.forEach(function (slot) {
      var idx = slot.minutes < 12 * 60 ? 0 : slot.minutes < 17 * 60 ? 1 : 2;
      groups[idx].items.push(slot);
    });
    return groups.filter(function (g) { return g.items.length; });
  }

  function slotButtons(slots, selected) {
    return slots.map(function (slot) {
      var isSel = slot.time === selected;
      return '<button type="button" class="slot' + (isSel ? " is-selected" : "") + '" data-time="' + slot.time +
        '" data-label="' + escapeHtml(slot.label) + '" aria-pressed="' + (isSel ? "true" : "false") + '">' + escapeHtml(slot.label) + "</button>";
    }).join("");
  }

  function loadingSkeleton(count) {
    var html = '<div class="slots-loading" aria-hidden="true">';
    for (var i = 0; i < (count || 8); i++) html += "<span></span>";
    return html + '</div><p class="sr-only">Loading available times…</p>';
  }

  /* ------------------------------------------------------------------
     Public booking wizard
     ------------------------------------------------------------------ */

  var bookingForm = $("form[data-booking]");
  if (bookingForm) initBookingWizard(bookingForm);

  function initBookingWizard(form) {
    var ORDER = ["service", "dentist", "time", "details"];
    var steps = {};
    $$("[data-step]", form).forEach(function (el) { steps[el.getAttribute("data-step")] = el; });
    var slotsBox = $("[data-slots]", form);
    var timeInput = $("[data-time-input]", form);
    var strip = $("[data-date-strip]", form);
    var slotsUrl = form.getAttribute("data-slots-url");
    var hint = $("[data-dentist-hint]", form);
    var current = "service";
    var furthest = 0;
    var pointerChoice = false;
    var slotController = null;
    var lastSlots = [];

    function checked(name) { return $('input[name="' + name + '"]:checked', form); }

    function isComplete(name) {
      if (name === "service") return !!checked("service");
      if (name === "dentist") return !!checked("dentist");
      if (name === "time") return !!(checked("date") && timeInput.value);
      return false;
    }

    function setSummary() {
      var service = checked("service");
      var dentist = checked("dentist");
      var date = checked("date");
      var slotLabel = timeInput.dataset.label || (timeInput.value ? timeLabel(toMinutes(timeInput.value)) : "");

      var stepSummary = function (name, text) {
        var el = steps[name] && $("[data-step-summary]", steps[name]);
        if (el) el.textContent = text || "";
      };
      stepSummary("service", service ? service.dataset.label + " · " + service.dataset.meta : "");
      stepSummary("dentist", dentist ? dentist.dataset.label : "");
      stepSummary("time", date && timeInput.value ? date.dataset.label + " at " + slotLabel : "");

      var sum = function (key, text, empty) {
        var el = $('[data-sum="' + key + '"]');
        if (!el) return;
        el.textContent = text || empty;
        el.classList.toggle("is-empty", !text);
      };
      sum("service", service && service.dataset.label, "Not chosen yet");
      sum("dentist", dentist && dentist.dataset.label, "No preference");
      sum("date", date && date.dataset.label, "Not chosen yet");
      sum("time", timeInput.value ? slotLabel : "", "Not chosen yet");
      sum("price", service && service.dataset.price, "–");
    }

    function render() {
      var curIdx = ORDER.indexOf(current);
      ORDER.forEach(function (name, idx) {
        var el = steps[name];
        if (!el) return;
        el.classList.toggle("is-active", name === current);
        el.classList.toggle("is-done", idx < curIdx || (idx <= furthest && name !== current && isComplete(name)));
        el.classList.toggle("is-locked", idx > furthest);
      });
      setSummary();
    }

    function activate(name, opts) {
      opts = opts || {};
      current = name;
      furthest = Math.max(furthest, ORDER.indexOf(name));
      render();
      if (name === "time") ensureDate();
      if (opts.focus !== false) {
        var el = steps[name];
        var top = el.getBoundingClientRect().top;
        if (top < 70 || top > window.innerHeight * 0.6) {
          window.scrollTo({ top: top + window.scrollY - 96, behavior: "smooth" });
        }
        var focusTarget = name === "details" ? $("input:not([type=hidden])", el) : $("h2", el);
        if (focusTarget) {
          if (focusTarget.tagName === "H2") focusTarget.setAttribute("tabindex", "-1");
          setTimeout(function () { focusTarget.focus({ preventScroll: true }); }, 250);
        }
      }
    }

    function advance() {
      var idx = ORDER.indexOf(current);
      var next = ORDER[idx + 1] || "details";
      if (furthest > idx + 1) {
        // Re-editing an earlier step: jump back to the first unfinished step (or where the visitor was).
        next = ORDER[furthest];
        for (var i = idx + 1; i < furthest; i++) {
          if (!isComplete(ORDER[i])) { next = ORDER[i]; break; }
        }
      }
      activate(next);
    }

    function filterDentists() {
      var service = checked("service");
      var hidden = 0;
      $$("[data-dentist-option]", form).forEach(function (label) {
        var ids = (label.getAttribute("data-services") || "").split(",");
        var offers = !service || ids.indexOf(service.value) !== -1;
        label.hidden = !offers;
        if (!offers) {
          hidden++;
          var input = $("input", label);
          if (input.checked) {
            input.checked = false;
            var any = $('input[name="dentist"][value="any"]', form);
            if (any) any.checked = true;
          }
        }
      });
      if (hint) hint.hidden = hidden === 0;
    }

    function ensureDate() {
      if (!checked("date")) {
        var first = $('input[name="date"]:not(:disabled)', form);
        if (first) first.checked = true;
      }
      scrollChipIntoView();
      loadSlots();
    }

    function scrollChipIntoView() {
      var date = checked("date");
      if (!date || !strip) return;
      var chip = date.closest(".date-chip");
      var left = chip.offsetLeft - strip.offsetLeft - 8;
      if (left < strip.scrollLeft || left + chip.offsetWidth > strip.scrollLeft + strip.clientWidth) {
        strip.scrollTo({ left: Math.max(0, left), behavior: "smooth" });
      }
    }

    function clearTime() {
      // The chosen time is no longer valid (treatment, dentist or date changed): step back to "time".
      timeInput.value = "";
      delete timeInput.dataset.label;
      var timeIdx = ORDER.indexOf("time");
      if (furthest > timeIdx) furthest = timeIdx;
      if (ORDER.indexOf(current) > timeIdx) current = "time";
    }

    function renderSlots(data) {
      lastSlots = data.slots || [];
      if (!lastSlots.length) {
        var html = '<div class="next-available"><p>' + (data.open
          ? "No times left on <strong>" + escapeHtml(data.label) + "</strong> for this treatment."
          : "We're closed on <strong>" + escapeHtml(data.label) + "</strong>.") + "</p>";
        if (data.next_available) {
          html += '<button type="button" class="btn btn-soft btn-sm" data-goto-date="' + data.next_available.date + '">' +
            "Next available: " + escapeHtml(data.next_available.label) + "</button>";
        } else {
          html += '<p class="small muted">Please call us and we will find a time for you.</p>';
        }
        slotsBox.innerHTML = html + "</div>";
        if (timeInput.value) clearTime();
        render();
        return;
      }
      var selected = timeInput.value;
      var match = lastSlots.filter(function (s) { return s.time === selected; })[0];
      if (selected && !match) clearTime();
      if (match) timeInput.dataset.label = match.label;
      slotsBox.innerHTML = groupSlots(lastSlots).map(function (g) {
        return '<div class="slot-group"><p class="slot-group-title">' + icon(g.icon, 14) + " " + g.title +
          '</p><div class="slot-grid">' + slotButtons(g.items, timeInput.value) + "</div></div>";
      }).join("");
      render();
    }

    function loadSlots() {
      var service = checked("service");
      var date = checked("date");
      if (!service) {
        slotsBox.innerHTML = '<p class="slots-empty">Choose a treatment to see available times.</p>';
        return;
      }
      if (!date) {
        slotsBox.innerHTML = '<p class="slots-empty">Choose a date to see available times.</p>';
        return;
      }
      var dentist = checked("dentist");
      var params = new URLSearchParams({ service: service.value, date: date.value, dentist: dentist ? dentist.value : "any" });
      if (slotController) slotController.abort();
      slotController = new AbortController();
      slotsBox.innerHTML = loadingSkeleton(8);
      getJSON(slotsUrl + "?" + params.toString(), slotController.signal)
        .then(renderSlots)
        .catch(function (err) {
          if (err.name === "AbortError") return;
          slotsBox.innerHTML = '<div class="next-available"><p>We couldn\'t load the times just now.</p>' +
            '<button type="button" class="btn btn-secondary btn-sm" data-retry-slots>Try again</button></div>';
        });
    }

    var loadSlotsSoon = debounce(loadSlots, 150);

    // Visitors who click a card move straight on; keyboard users get a "Continue" button instead.
    form.addEventListener("pointerdown", function (e) {
      pointerChoice = !!e.target.closest(".option-card");
    });
    form.addEventListener("keydown", function () { pointerChoice = false; });

    form.addEventListener("click", function (e) {
      var input = e.target.closest('input[name="service"], input[name="dentist"]');
      if (input && pointerChoice) {
        pointerChoice = false;
        var stepName = input.name;
        setTimeout(function () { if (current === stepName) advance(); }, 240);
        return;
      }
      var next = e.target.closest("[data-step-next]");
      if (next) {
        var name = next.closest("[data-step]").getAttribute("data-step");
        if (isComplete(name)) advance();
        else toast(name === "service" ? "Please choose a treatment first." : "Please make a choice first.", "info");
        return;
      }
      var edit = e.target.closest("[data-step-edit]");
      if (edit) {
        activate(edit.closest("[data-step]").getAttribute("data-step"));
        return;
      }
      var slot = e.target.closest(".slot[data-time]");
      if (slot && slotsBox.contains(slot)) {
        timeInput.value = slot.getAttribute("data-time");
        timeInput.dataset.label = slot.getAttribute("data-label");
        $$(".slot", slotsBox).forEach(function (b) {
          var on = b === slot;
          b.classList.toggle("is-selected", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
        furthest = Math.max(furthest, ORDER.indexOf("time"));
        setTimeout(function () { activate("details"); }, 180);
        return;
      }
      var goto = e.target.closest("[data-goto-date]");
      if (goto) {
        var radio = $('input[name="date"][value="' + goto.getAttribute("data-goto-date") + '"]', form);
        if (radio) {
          radio.checked = true;
          scrollChipIntoView();
          setSummary();
          loadSlots();
        }
        return;
      }
      if (e.target.closest("[data-retry-slots]")) loadSlots();
      if (e.target.closest("[data-strip-prev]")) strip.scrollBy({ left: -strip.clientWidth * 0.8, behavior: "smooth" });
      if (e.target.closest("[data-strip-next]")) strip.scrollBy({ left: strip.clientWidth * 0.8, behavior: "smooth" });
    });

    form.addEventListener("change", function (e) {
      var name = e.target.name;
      if (name === "service") {
        filterDentists();
        if (furthest >= ORDER.indexOf("time")) loadSlotsSoon();
      } else if (name === "dentist") {
        if (furthest >= ORDER.indexOf("time")) loadSlotsSoon();
      } else if (name === "date") {
        loadSlotsSoon();
      }
      setSummary();
    });

    form.addEventListener("submit", function (e) {
      if (!checked("service")) { e.preventDefault(); activate("service"); toast("Please choose a treatment.", "info"); return; }
      if (!timeInput.value || !checked("date")) { e.preventDefault(); activate("time"); toast("Please pick a time for your visit.", "info"); return; }
      var submit = $(".booking-submit", form);
      if (submit) {
        submit.classList.add("is-loading");
        submit.setAttribute("aria-disabled", "true");
      }
    });

    // Add a "Continue" button to the choice steps (shown only with JavaScript).
    ["service", "dentist"].forEach(function (name) {
      var body = steps[name] && $(".step-body", steps[name]);
      if (!body) return;
      var bar = document.createElement("div");
      bar.className = "step-actions";
      bar.innerHTML = '<button type="button" class="btn btn-primary" data-step-next>Continue</button>';
      body.appendChild(bar);
    });

    // Starting point: the first unfinished step (prefilled links can land directly on a later step).
    filterDentists();
    var hasErrors = !!$(".field-error, .alert-danger", form);
    var start = "details";
    for (var i = 0; i < ORDER.length - 1; i++) {
      if (!isComplete(ORDER[i])) { start = ORDER[i]; break; }
    }
    if (start === "dentist" && !hasErrors) start = checked("service") ? "time" : "service";
    furthest = ORDER.indexOf(start);
    current = start;
    render();
    if (checked("service") && (start === "time" || start === "details")) ensureDate();
    if (hasErrors) {
      var firstError = $(".has-error input, .has-error select, .has-error textarea", form);
      if (start === "details" && firstError) setTimeout(function () { firstError.focus(); }, 100);
    }
  }

  /* ------------------------------------------------------------------
     Staff appointment form: patient filter, dentist filter, free times
     ------------------------------------------------------------------ */

  $$("input[data-filter-select]").forEach(function (input) {
    var select = $(input.getAttribute("data-filter-select"));
    if (!select) return;
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      var visible = [];
      $$("option", select).forEach(function (opt) {
        if (!opt.value) return;
        var show = !q || opt.textContent.toLowerCase().indexOf(q) !== -1;
        opt.hidden = !show;
        opt.disabled = !show && !opt.selected;
        if (show) visible.push(opt);
      });
      if (q && visible.length === 1 && select.value !== visible[0].value) {
        select.value = visible[0].value;
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
  });

  var apptForm = $("form[data-appointment-form]");
  if (apptForm) initAppointmentForm(apptForm);

  function initAppointmentForm(form) {
    var box = $("[data-staff-slots]", form);
    var url = form.getAttribute("data-slots-url");
    var exclude = form.getAttribute("data-exclude");
    var service = form.elements.service;
    var dentist = form.elements.dentist;
    var date = form.elements.date;
    var start = form.elements.start_time;
    var end = form.elements.end_time;
    var mapEl = $("#dentist-services");
    var durationsEl = $("#service-durations");
    var dentistServices = mapEl ? JSON.parse(mapEl.textContent) : {};
    var durations = durationsEl ? JSON.parse(durationsEl.textContent) : {};
    var controller = null;

    function filterDentistOptions() {
      if (!service || !dentist || !service.value) return;
      $$("option", dentist).forEach(function (opt) {
        if (!opt.value) return;
        var offered = (dentistServices[opt.value] || []).map(String);
        var ok = offered.indexOf(String(service.value)) !== -1;
        opt.disabled = !ok && !opt.selected;
        opt.textContent = opt.textContent.replace(/ \(doesn't offer this\)$/, "") + (ok ? "" : " (doesn't offer this)");
      });
    }

    function load() {
      if (!box) return;
      if (!service.value || !dentist.value || !date.value) {
        box.innerHTML = '<p class="muted small">Choose a treatment, dentist and date to see free times.</p>';
        return;
      }
      var params = new URLSearchParams({ service: service.value, dentist: dentist.value, date: date.value });
      if (exclude) params.set("exclude", exclude);
      if (controller) controller.abort();
      controller = new AbortController();
      box.innerHTML = loadingSkeleton(10);
      getJSON(url + "?" + params.toString(), controller.signal)
        .then(function (data) {
          if (!data.slots.length) {
            box.innerHTML = '<p class="muted small">' + escapeHtml(data.message || "No free times.") + "</p>";
            return;
          }
          var current = (start.value || "").slice(0, 5);
          box.innerHTML = '<div class="slot-grid">' + slotButtons(data.slots, current) + "</div>";
        })
        .catch(function (err) {
          if (err.name !== "AbortError") box.innerHTML = '<p class="muted small">Couldn\'t load free times. You can still type a start time.</p>';
        });
    }

    var loadSoon = debounce(load, 200);

    form.addEventListener("change", function (e) {
      if (e.target === service) filterDentistOptions();
      if (e.target === service || e.target === dentist || e.target === date) loadSoon();
    });

    if (box) {
      box.addEventListener("click", function (e) {
        var slot = e.target.closest(".slot[data-time]");
        if (!slot) return;
        start.value = slot.getAttribute("data-time");
        var minutes = durations[service.value];
        if (end) end.value = minutes ? fromMinutes(toMinutes(start.value) + minutes) : "";
        $$(".slot", box).forEach(function (b) {
          var on = b === slot;
          b.classList.toggle("is-selected", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
      });
    }

    filterDentistOptions();
    load();
  }

  /* ------------------------------------------------------------------
     Calendar: click an empty time to book it
     ------------------------------------------------------------------ */

  $$("[data-cal-col]").forEach(function (col) {
    if (col.classList.contains("is-off")) return;
    var startMin = parseInt(col.getAttribute("data-start"), 10);
    var endMin = parseInt(col.getAttribute("data-end"), 10);
    var span = endMin - startMin;
    var ghost = null;

    function minutesAt(clientY) {
      var rect = col.getBoundingClientRect();
      var ratio = Math.min(Math.max((clientY - rect.top) / rect.height, 0), 0.9999);
      var raw = startMin + ratio * span;
      return Math.min(Math.floor(raw / 15) * 15, endMin - 15);
    }

    function hideGhost() {
      if (ghost) { ghost.remove(); ghost = null; }
    }

    function isBlocked(clientY) {
      // Hatched areas are breaks or hours this dentist doesn't work.
      return $$(".cal-off", col).some(function (block) {
        var r = block.getBoundingClientRect();
        return clientY >= r.top && clientY < r.bottom;
      });
    }

    col.addEventListener("mousemove", function (e) {
      if (e.target.closest(".cal-event") || isBlocked(e.clientY)) { hideGhost(); col.style.cursor = e.target.closest(".cal-event") ? "" : "not-allowed"; return; }
      col.style.cursor = "";
      var minutes = minutesAt(e.clientY);
      if (!ghost) {
        ghost = document.createElement("span");
        ghost.className = "cal-ghost";
        ghost.setAttribute("aria-hidden", "true");
        col.appendChild(ghost);
      }
      var rect = col.getBoundingClientRect();
      ghost.style.top = ((minutes - startMin) / span) * 100 + "%";
      ghost.style.height = Math.max((15 / span) * rect.height, 20) + "px";
      ghost.innerHTML = icon("plus", 12) + " " + timeLabel(minutes);
    });
    col.addEventListener("mouseleave", hideGhost);

    col.addEventListener("click", function (e) {
      if (e.target.closest(".cal-event") || isBlocked(e.clientY)) return;
      var minutes = minutesAt(e.clientY);
      var params = new URLSearchParams({ date: col.getAttribute("data-date"), time: fromMinutes(minutes) });
      var dentistId = col.getAttribute("data-dentist");
      if (dentistId) params.set("dentist", dentistId);
      window.location.href = col.getAttribute("data-create-url") + "?" + params.toString();
    });
  });

  /* ------------------------------------------------------------------
     Public site: motion and interactive sections
     Optional polish on top of working HTML. Each part checks for its
     markup first, and nothing moves when the visitor asks for reduced motion.
     ------------------------------------------------------------------ */

  var docEl = document.documentElement;
  var motionQuery = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  var finePointer = window.matchMedia ? window.matchMedia("(hover: hover) and (pointer: fine)").matches : false;

  function reducedMotion() { return motionQuery.matches; }
  function smooth() { return reducedMotion() ? "auto" : "smooth"; }
  function canObserve() { return "IntersectionObserver" in window; }
  function escapeRegExp(text) { return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

  // Photos fade in once loaded. Images that are already there are marked first so they never blink.
  function initPhotos() {
    $$("img.photo").forEach(function (img) {
      if (img.complete || img.getAttribute("fetchpriority") === "high") {
        img.classList.add("is-loaded");
        return;
      }
      var done = function () { img.classList.add("is-loaded"); };
      img.addEventListener("load", done, { once: true });
      img.addEventListener("error", done, { once: true });
    });
  }

  // Scroll reveal: [data-reveal] elements and the children of [data-reveal-group], staggered.
  // After the entrance the element is "settled" so its own hover transitions apply again.
  function settle(el) {
    el.classList.remove("is-shown");
    el.classList.add("is-settled");
    el.style.removeProperty("--i");
  }

  function reveal(el) {
    if (el.classList.contains("is-shown") || el.classList.contains("is-settled")) return;
    el.classList.add("is-shown");
    var delay = (parseFloat(el.style.getPropertyValue("--i")) || 0) * 90;
    setTimeout(function () { settle(el); }, 900 + delay);
  }

  function initReveal() {
    var items = $$("[data-reveal]");
    $$("[data-reveal-group]").forEach(function (group) {
      Array.prototype.forEach.call(group.children, function (child, i) {
        child.style.setProperty("--i", Math.min(i, 8));
        items.push(child);
      });
    });
    if (!items.length) return;
    if (reducedMotion() || !canObserve()) { items.forEach(settle); return; }
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        reveal(entry.target);
        observer.unobserve(entry.target);
      });
    }, { rootMargin: "0px 0px -6% 0px", threshold: 0.1 });
    items.forEach(function (el) { observer.observe(el); });
    window.addEventListener("beforeprint", function () { items.forEach(settle); });
  }

  // Header shadow, reading progress, back-to-top button and the mobile "Book" bar.
  function initScrollUI() {
    var header = $(".site-header");
    if (!header) return;
    var bar = $("[data-scroll-progress]");
    var toTop = $("[data-to-top]");
    var mobileCta = $("[data-mobile-cta]");
    var footer = $(".site-footer");
    var footerInView = false;
    var queued = false;

    function update() {
      queued = false;
      var y = window.scrollY || window.pageYOffset;
      var max = document.documentElement.scrollHeight - window.innerHeight;
      header.classList.toggle("is-scrolled", y > 8);
      if (bar) bar.style.transform = "scaleX(" + (max > 0 ? Math.min(1, y / max).toFixed(4) : 0) + ")";
      if (toTop) toTop.classList.toggle("is-shown", y > window.innerHeight * 0.9);
      if (mobileCta) {
        var on = y > 480 && !footerInView;
        mobileCta.classList.toggle("is-shown", on);
        document.body.classList.toggle("mobile-cta-on", on);
      }
    }
    function queue() {
      if (queued) return;
      queued = true;
      requestAnimationFrame(update);
    }

    if (toTop) {
      toTop.hidden = false;
      toTop.addEventListener("click", function () {
        window.scrollTo({ top: 0, behavior: smooth() });
        var brand = $(".site-header .brand");
        if (brand) brand.focus({ preventScroll: true });
      });
    }
    if (mobileCta) {
      mobileCta.hidden = false;
      if (footer && canObserve()) {
        new IntersectionObserver(function (entries) {
          footerInView = entries[0].isIntersecting;
          queue();
        }).observe(footer);
      }
    }
    window.addEventListener("scroll", queue, { passive: true });
    window.addEventListener("resize", queue);
    update();
  }

  // A soft light follows the pointer across cards marked .spot.
  function initSpotlight() {
    if (!finePointer) return;
    document.addEventListener("pointermove", function (e) {
      var card = e.target.closest && e.target.closest(".spot");
      if (!card) return;
      var rect = card.getBoundingClientRect();
      card.style.setProperty("--mx", (e.clientX - rect.left).toFixed(0) + "px");
      card.style.setProperty("--my", (e.clientY - rect.top).toFixed(0) + "px");
    }, { passive: true });
  }

  // Layers inside [data-tilt] drift with the pointer; data-depth sets how far, in pixels.
  function initTilt() {
    if (!finePointer || reducedMotion()) return;
    $$("[data-tilt]").forEach(function (area) {
      var zone = area.closest("section") || area;
      var layers = $$("[data-depth]", area);
      var x = 0, y = 0, frame = null;
      function apply() {
        frame = null;
        layers.forEach(function (layer) {
          var depth = parseFloat(layer.getAttribute("data-depth")) || 0;
          layer.style.translate = (x * depth).toFixed(1) + "px " + (y * depth).toFixed(1) + "px";
        });
      }
      zone.addEventListener("pointermove", function (e) {
        var rect = zone.getBoundingClientRect();
        x = ((e.clientX - rect.left) / rect.width - 0.5) * 2;
        y = ((e.clientY - rect.top) / rect.height - 0.5) * 2;
        if (!frame) frame = requestAnimationFrame(apply);
      });
      zone.addEventListener("pointerleave", function () {
        x = 0; y = 0;
        if (!frame) frame = requestAnimationFrame(apply);
      });
    });
  }

  // [data-parallax="0.06"] moves an element slightly against the scroll, measured from its parent.
  function initParallax() {
    var items = $$("[data-parallax]");
    if (!items.length || reducedMotion() || !canObserve()) return;
    var visible = [];
    var queued = false;
    function apply() {
      queued = false;
      var middle = window.innerHeight / 2;
      visible.forEach(function (el) {
        var rect = el.parentElement.getBoundingClientRect();
        var speed = parseFloat(el.getAttribute("data-parallax")) || 0.05;
        var shift = (rect.top + rect.height / 2 - middle) * -speed;
        // Capped so a layer never drifts onto the text next to it.
        el.style.translate = "0 " + Math.max(-28, Math.min(28, shift)).toFixed(1) + "px";
      });
    }
    function queue() {
      if (queued) return;
      queued = true;
      requestAnimationFrame(apply);
    }
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var at = visible.indexOf(entry.target);
        if (entry.isIntersecting && at === -1) visible.push(entry.target);
        if (!entry.isIntersecting && at !== -1) visible.splice(at, 1);
      });
      queue();
    });
    items.forEach(function (el) { observer.observe(el); });
    window.addEventListener("scroll", queue, { passive: true });
  }

  // Horizontal chip rows fade at an edge that has more chips behind it.
  function initScrollFades() {
    $$("[data-scroll-fade]").forEach(function (row) {
      function update() {
        var rest = row.scrollWidth - row.clientWidth - row.scrollLeft;
        // A few pixels of slack: scroll snapping can leave the row nudged past its padding.
        row.classList.toggle("fade-start", row.scrollLeft > 8);
        row.classList.toggle("fade-end", rest > 8);
      }
      row.addEventListener("scroll", update, { passive: true });
      window.addEventListener("resize", debounce(update, 150));
      update();
    });
  }

  // Hero headline: the last words rotate. Phrases too wide for the line are skipped.
  function initRotator() {
    $$("[data-rotator]").forEach(function (rotator) {
      var words = $$(".rotator-word", rotator);
      if (words.length < 2 || reducedMotion()) return;
      var index = 0, timer = null, inView = true;

      function fit() {
        var width = rotator.clientWidth;
        words.forEach(function (word) {
          word.classList.remove("is-skipped");
          if (!word.classList.contains("is-active") && word.scrollWidth > width + 1) word.classList.add("is-skipped");
        });
      }
      function next() {
        var to = index;
        do { to = (to + 1) % words.length; } while (to !== index && words[to].classList.contains("is-skipped"));
        if (to === index) return;
        var leaving = words[index];
        leaving.classList.remove("is-active");
        leaving.classList.add("is-leaving");
        words[to].classList.add("is-active");
        index = to;
        setTimeout(function () { leaving.classList.remove("is-leaving"); }, 800);
      }
      function schedule() {
        clearInterval(timer);
        timer = null;
        if (inView && !document.hidden) timer = setInterval(next, 2800);
      }

      fit();
      window.addEventListener("resize", debounce(fit, 150));
      document.addEventListener("visibilitychange", schedule);
      if (canObserve()) {
        new IntersectionObserver(function (entries) {
          inView = entries[0].isIntersecting;
          schedule();
        }).observe(rotator);
      }
      schedule();
    });
  }

  // Numbers count up the first time they scroll into view. The final text is restored exactly.
  function countUp(el) {
    var text = el.textContent.trim();
    var match = text.match(/^([^\d]*)(\d[\d,]*(?:\.\d+)?)(.*)$/);
    if (!match) return;
    var target = parseFloat(match[2].replace(/,/g, ""));
    if (!target) return;
    var decimals = (match[2].split(".")[1] || "").length;
    var commas = match[2].indexOf(",") !== -1;
    var start = null;
    // Screen readers get the final number; only the visible copy counts.
    var shown = document.createElement("span");
    var spoken = document.createElement("span");
    shown.setAttribute("aria-hidden", "true");
    spoken.className = "sr-only";
    spoken.textContent = text;
    el.textContent = "";
    el.appendChild(shown);
    el.appendChild(spoken);
    function format(value) {
      var out = value.toFixed(decimals);
      if (commas) out = out.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
      return match[1] + out + match[3];
    }
    function frame(now) {
      if (start === null) start = now;
      var t = Math.min(1, (now - start) / 1400);
      if (t < 1) {
        shown.textContent = format(target * (1 - Math.pow(1 - t, 3)));
        requestAnimationFrame(frame);
      } else {
        el.textContent = text;
      }
    }
    shown.textContent = format(0);
    requestAnimationFrame(frame);
  }

  function initCountUp() {
    var items = $$("[data-count-up], .kpi-value");
    if (!items.length || reducedMotion() || !canObserve()) return;
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        observer.unobserve(entry.target);
        countUp(entry.target);
      });
    }, { threshold: 0.6 });
    items.forEach(function (el) { observer.observe(el); });
  }

  // Tabs (treatment explorer). Without JavaScript the tabs are links to stacked panels.
  function initTabs() {
    $$("[data-tabs]").forEach(function (wrap) {
      var list = $("[data-tablist]", wrap);
      var tabs = $$("[data-tab]", wrap);
      var panels = $$("[data-tab-panel]", wrap);
      if (!list || tabs.length < 2 || tabs.length !== panels.length) return;

      list.setAttribute("role", "tablist");
      tabs.forEach(function (tab, i) {
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-controls", panels[i].id);
        panels[i].setAttribute("role", "tabpanel");
        panels[i].setAttribute("aria-labelledby", tab.id);
        panels[i].setAttribute("tabindex", "0");
      });

      function select(index, focus) {
        tabs.forEach(function (tab, i) {
          var on = i === index;
          tab.setAttribute("aria-selected", on ? "true" : "false");
          tab.setAttribute("tabindex", on ? "0" : "-1");
          panels[i].hidden = !on;
        });
        if (focus) tabs[index].focus();
        var tab = tabs[index];
        var left = tab.offsetLeft - list.offsetLeft;
        if (left < list.scrollLeft || left + tab.offsetWidth > list.scrollLeft + list.clientWidth) {
          list.scrollTo({ left: Math.max(0, left - 16), behavior: smooth() });
        }
      }

      tabs.forEach(function (tab, i) {
        tab.addEventListener("click", function (e) {
          e.preventDefault();
          select(i, false);
        });
        tab.addEventListener("keydown", function (e) {
          var to = null;
          if (e.key === "ArrowRight" || e.key === "ArrowDown") to = (i + 1) % tabs.length;
          else if (e.key === "ArrowLeft" || e.key === "ArrowUp") to = (i - 1 + tabs.length) % tabs.length;
          else if (e.key === "Home") to = 0;
          else if (e.key === "End") to = tabs.length - 1;
          if (to === null) return;
          e.preventDefault();
          select(to, true);
        });
        // Start loading a panel's photo as soon as the pointer heads for its tab.
        tab.addEventListener("pointerenter", function () {
          var img = $("img[loading='lazy']", panels[i]);
          if (img) img.loading = "eager";
        }, { once: true });
      });

      var start = 0;
      panels.forEach(function (panel, i) { if ("#" + panel.id === location.hash) start = i; });
      select(start, false);
      wrap.classList.add("is-ready");
    });
  }

  // Before / after slider: drag anywhere on the photo, or use the arrow keys on the hidden range.
  function initCompare() {
    $$("[data-compare]").forEach(function (frame) {
      var range = $("[data-compare-range]", frame);
      var touched = false;
      var drag = null;

      function set(value) {
        var pos = Math.max(0, Math.min(100, value));
        frame.style.setProperty("--pos", pos.toFixed(2) + "%");
        frame.classList.toggle("hide-before", pos < 16);
        frame.classList.toggle("hide-after", pos > 84);
        if (range) {
          range.value = Math.round(pos);
          range.setAttribute("aria-valuetext", Math.round(pos) + "% before, " + (100 - Math.round(pos)) + "% after");
        }
      }
      function fromPointer(e) {
        var rect = frame.getBoundingClientRect();
        return ((e.clientX - rect.left) / rect.width) * 100;
      }

      frame.addEventListener("pointerdown", function (e) {
        if (e.button !== 0) return;
        touched = true;
        drag = { id: e.pointerId, touch: e.pointerType !== "mouse" };
        frame.setPointerCapture(e.pointerId);
        frame.classList.add("is-dragging");
        if (!drag.touch) set(fromPointer(e)); // on touch, wait for movement so a scroll gesture doesn't jump it
        if (range) range.focus({ preventScroll: true });
      });
      frame.addEventListener("pointermove", function (e) {
        if (drag && drag.id === e.pointerId) set(fromPointer(e));
      });
      function end() {
        drag = null;
        frame.classList.remove("is-dragging");
      }
      frame.addEventListener("pointerup", end);
      frame.addEventListener("pointercancel", end);
      frame.addEventListener("lostpointercapture", end);
      if (range) {
        range.addEventListener("input", function () {
          touched = true;
          set(parseFloat(range.value));
        });
      }
      set(50);

      // One gentle sweep the first time it comes into view, so it reads as draggable.
      if (reducedMotion() || !canObserve()) return;
      var observer = new IntersectionObserver(function (entries) {
        if (!entries[0].isIntersecting) return;
        observer.disconnect();
        setTimeout(function () { if (!touched) sweep(); }, 450);
      }, { threshold: 0.6 });
      observer.observe(frame);

      function sweep() {
        var keys = [[0, 50], [0.32, 30], [0.68, 68], [1, 50]];
        var start = null;
        function step(now) {
          if (touched) return;
          if (start === null) start = now;
          var t = Math.min(1, (now - start) / 1900);
          for (var k = 1; k < keys.length; k++) {
            if (t <= keys[k][0]) {
              var a = keys[k - 1], b = keys[k];
              var local = (t - a[0]) / (b[0] - a[0]);
              var eased = local < 0.5 ? 2 * local * local : 1 - Math.pow(-2 * local + 2, 2) / 2;
              set(a[1] + (b[1] - a[1]) * eased);
              break;
            }
          }
          if (t < 1) requestAnimationFrame(step);
        }
        requestAnimationFrame(step);
      }
    });
  }

  // Reviews: one at a time, auto-advancing with a pause button. Stops on hover, focus,
  // when off screen, in a background tab, and for reduced motion.
  function initQuotes() {
    $$("[data-quotes]").forEach(function (wrap) {
      var quotes = $$("[data-quote]", wrap);
      var stage = $("[data-quotes-stage]", wrap);
      var controls = $("[data-quotes-controls]", wrap);
      if (quotes.length < 2 || !stage || !controls) return;
      var progress = $("[data-quotes-progress]", wrap);
      var toggle = $("[data-quotes-toggle]", wrap);
      var counter = $("[data-quotes-index]", wrap);
      var DELAY = 7000;
      var index = 0, timer = null;
      var paused = reducedMotion(), hovering = false, focused = false, inView = false;

      controls.hidden = false;
      stage.setAttribute("aria-roledescription", "carousel");
      stage.setAttribute("aria-label", "Patient reviews");
      quotes.forEach(function (quote, i) {
        quote.setAttribute("role", "group");
        quote.setAttribute("aria-roledescription", "slide");
        quote.setAttribute("aria-label", (i + 1) + " of " + quotes.length);
      });
      wrap.style.setProperty("--quote-ms", DELAY + "ms");

      function running() { return !paused && !hovering && !focused && inView && !document.hidden; }
      function restart() {
        clearTimeout(timer);
        if (progress) {
          progress.hidden = paused;
          progress.classList.remove("is-running");
        }
        if (!running()) return;
        if (progress) {
          void progress.offsetWidth; // restart the CSS animation
          progress.classList.add("is-running");
        }
        timer = setTimeout(function () { show(index + 1); }, DELAY);
      }
      function show(i) {
        index = (i + quotes.length) % quotes.length;
        quotes.forEach(function (quote, k) { quote.classList.toggle("is-active", k === index); });
        if (counter) counter.textContent = index + 1;
        restart();
      }
      function setPaused(value) {
        paused = value;
        if (toggle) {
          toggle.classList.toggle("is-paused", paused);
          toggle.setAttribute("aria-label", paused ? "Play the reviews" : "Pause the reviews");
        }
        stage.setAttribute("aria-live", paused ? "polite" : "off");
        restart();
      }

      $("[data-quotes-prev]", wrap).addEventListener("click", function () { show(index - 1); });
      $("[data-quotes-next]", wrap).addEventListener("click", function () { show(index + 1); });
      if (toggle) toggle.addEventListener("click", function () { setPaused(!paused); });
      wrap.addEventListener("mouseenter", function () { hovering = true; restart(); });
      wrap.addEventListener("mouseleave", function () { hovering = false; restart(); });
      wrap.addEventListener("focusin", function () { focused = true; restart(); });
      wrap.addEventListener("focusout", function (e) {
        if (!wrap.contains(e.relatedTarget)) { focused = false; restart(); }
      });
      document.addEventListener("visibilitychange", restart);

      var touchX = null;
      stage.addEventListener("touchstart", function (e) { touchX = e.touches[0].clientX; }, { passive: true });
      stage.addEventListener("touchend", function (e) {
        if (touchX === null) return;
        var dx = e.changedTouches[0].clientX - touchX;
        touchX = null;
        if (Math.abs(dx) > 40) show(index + (dx < 0 ? 1 : -1));
      });

      if (canObserve()) {
        new IntersectionObserver(function (entries) {
          inView = entries[0].isIntersecting;
          restart();
        }, { threshold: 0.35 }).observe(stage);
      }
      wrap.classList.add("is-ready");
      setPaused(paused);
      show(0);
    });
  }

  // Studio gallery: arrows, drag to scroll with a mouse, and a lightbox with keyboard support.
  function initGallery() {
    $$("[data-gallery]").forEach(function (gallery) {
      var track = $("[data-gallery-track]", gallery);
      if (!track) return;
      var section = gallery.closest("section") || document;
      var nav = $("[data-gallery-nav]", section);
      var prev = $("[data-gallery-prev]", section);
      var next = $("[data-gallery-next]", section);
      var links = $$("[data-lightbox]", gallery);

      function updateNav() {
        var max = track.scrollWidth - track.clientWidth - 2;
        if (prev) prev.disabled = track.scrollLeft <= 2;
        if (next) next.disabled = track.scrollLeft >= max;
      }
      if (nav) nav.hidden = false;
      if (prev) prev.addEventListener("click", function () { track.scrollBy({ left: -track.clientWidth * 0.75, behavior: smooth() }); });
      if (next) next.addEventListener("click", function () { track.scrollBy({ left: track.clientWidth * 0.75, behavior: smooth() }); });
      track.addEventListener("scroll", debounce(updateNav, 60), { passive: true });
      window.addEventListener("resize", debounce(updateNav, 150));
      updateNav();

      var drag = null;
      track.addEventListener("dragstart", function (e) { e.preventDefault(); });
      track.addEventListener("pointerdown", function (e) {
        if (e.pointerType === "mouse" && e.button === 0) drag = { x: e.clientX, left: track.scrollLeft, moved: false };
      });
      window.addEventListener("pointermove", function (e) {
        if (!drag) return;
        var dx = e.clientX - drag.x;
        if (!drag.moved && Math.abs(dx) > 6) {
          drag.moved = true;
          track.classList.add("is-dragging");
        }
        if (drag.moved) track.scrollLeft = drag.left - dx;
      });
      window.addEventListener("pointerup", function () {
        if (!drag) return;
        var moved = drag.moved;
        drag = null;
        if (!moved) return;
        // The click that ends a drag must not open the photo.
        var swallow = function (e) { e.preventDefault(); e.stopPropagation(); };
        track.addEventListener("click", swallow, true);
        setTimeout(function () {
          track.removeEventListener("click", swallow, true);
          track.classList.remove("is-dragging");
        }, 0);
      });

      var dialog = $("[data-lightbox-dialog]", section);
      if (!dialog || typeof dialog.showModal !== "function" || !links.length) return;
      var img = $("[data-lightbox-img]", dialog);
      var caption = $("[data-lightbox-caption]", dialog);
      var current = 0, opener = null;

      function open(i) {
        current = (i + links.length) % links.length;
        var link = links[current];
        var thumb = $("img", link);
        img.classList.remove("is-swapping");
        void img.offsetWidth;
        img.classList.add("is-swapping");
        img.src = link.getAttribute("href");
        img.alt = thumb ? thumb.alt : "";
        caption.textContent = link.getAttribute("data-caption") || "";
        if (!dialog.open) dialog.showModal();
      }
      links.forEach(function (link, i) {
        link.addEventListener("click", function (e) {
          if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
          e.preventDefault();
          opener = link;
          open(i);
        });
      });
      $("[data-lightbox-prev]", dialog).addEventListener("click", function () { open(current - 1); });
      $("[data-lightbox-next]", dialog).addEventListener("click", function () { open(current + 1); });
      $("[data-lightbox-close]", dialog).addEventListener("click", function () { dialog.close(); });
      dialog.addEventListener("keydown", function (e) {
        if (e.key === "ArrowLeft") { e.preventDefault(); open(current - 1); }
        else if (e.key === "ArrowRight") { e.preventDefault(); open(current + 1); }
      });
      dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });
      dialog.addEventListener("close", function () { if (opener) opener.focus(); });
    });
  }

  // "Open now" labels, kept current in the clinic's own time zone.
  function initOpenStatus() {
    var labels = $$("[data-open-status]");
    var source = $("#clinic-clock");
    if (!labels.length || !source || !window.Intl) return;
    var clock, formatter;
    try {
      clock = JSON.parse(source.textContent);
      formatter = new Intl.DateTimeFormat("en-US", {
        timeZone: clock.timeZone, weekday: "short", hour: "numeric", minute: "numeric", hourCycle: "h23"
      });
    } catch (err) {
      return;
    }
    var SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    var NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

    function now() {
      var parts = {};
      formatter.formatToParts(new Date()).forEach(function (part) { parts[part.type] = part.value; });
      return { day: SHORT.indexOf(parts.weekday), minutes: (parseInt(parts.hour, 10) % 24) * 60 + parseInt(parts.minute, 10) };
    }
    function status() {
      var at = now();
      var today = clock.hours[String(at.day)];
      if (today && toMinutes(today[0]) <= at.minutes && at.minutes < toMinutes(today[1])) {
        return { open: true, text: "Open now · closes at " + timeLabel(toMinutes(today[1])) };
      }
      for (var offset = 0; offset < 8; offset++) {
        var day = (at.day + offset) % 7;
        var hours = clock.hours[String(day)];
        if (!hours || (offset === 0 && at.minutes >= toMinutes(hours[0]))) continue;
        var when = offset === 0 ? "today" : offset === 1 ? "tomorrow" : NAMES[day];
        return { open: false, text: "Closed now · opens " + when + " at " + timeLabel(toMinutes(hours[0])) };
      }
      return { open: false, text: "Closed now" };
    }
    function render() {
      var current = status();
      labels.forEach(function (label) {
        label.classList.toggle("is-open", current.open);
        var text = $("[data-open-text]", label);
        if (text && text.textContent !== current.text) text.textContent = current.text;
      });
    }
    render();
    setInterval(render, 60000);
  }

  // FAQ search: filters the questions, highlights matches and opens answers that match.
  function initFaq() {
    var input = $("[data-faq-search]");
    if (!input) return;
    var wrap = $("[data-faq-search-wrap]");
    var items = $$("[data-faq-item]");
    var empty = $("[data-faq-empty]");
    var status = $("[data-faq-status]");
    if (wrap) wrap.hidden = false;

    function unmark(el) {
      $$("mark", el).forEach(function (mark) {
        var parent = mark.parentNode;
        parent.replaceChild(document.createTextNode(mark.textContent), mark);
        parent.normalize();
      });
    }
    function mark(el, pattern) {
      var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
      var nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach(function (node) {
        var parts = node.nodeValue.split(pattern);
        if (parts.length < 2) return;
        var fragment = document.createDocumentFragment();
        parts.forEach(function (part, i) {
          if (!part) return;
          if (i % 2) {
            var hit = document.createElement("mark");
            hit.textContent = part;
            fragment.appendChild(hit);
          } else {
            fragment.appendChild(document.createTextNode(part));
          }
        });
        node.parentNode.replaceChild(fragment, node);
      });
    }

    input.addEventListener("input", debounce(function () {
      var term = input.value.trim().toLowerCase();
      var words = term ? term.split(/\s+/) : [];
      var pattern = words.length ? new RegExp("(" + words.map(escapeRegExp).join("|") + ")", "gi") : null;
      var shown = 0;
      items.forEach(function (item) {
        unmark(item);
        if (!words.length) {
          item.hidden = false;
          if (item.hasAttribute("data-was-open")) {
            item.open = item.getAttribute("data-was-open") === "1";
            item.removeAttribute("data-was-open");
          }
          shown++;
          return;
        }
        if (!item.hasAttribute("data-was-open")) item.setAttribute("data-was-open", item.open ? "1" : "0");
        var text = item.textContent.toLowerCase();
        var match = words.every(function (word) { return text.indexOf(word) !== -1; });
        item.hidden = !match;
        if (!match) return;
        shown++;
        var answer = $(".faq-answer", item).textContent.toLowerCase();
        if (words.some(function (word) { return answer.indexOf(word) !== -1; })) item.open = true;
        mark(item, pattern);
      });
      if (empty) empty.hidden = shown > 0;
      if (status) {
        status.textContent = !words.length ? "" : shown === 0 ? "No questions match." :
          shown + (shown === 1 ? " question matches." : " questions match.");
      }
    }, 120));
  }

  // Treatments page: category chips and a search box filter the price list.
  function initServiceFilter() {
    var bar = $("[data-filter-bar]");
    if (!bar) return;
    var chips = $$("[data-filter]", bar);
    var input = $("[data-filter-search]", bar);
    var searchWrap = $("[data-filter-search-wrap]", bar);
    var groups = $$("[data-group]");
    var empty = $("[data-filter-empty]");
    var status = $("[data-filter-status]");
    var reset = $("[data-filter-reset]");
    var list = $("#treatment-list");
    var active = "all";
    if (searchWrap) searchWrap.hidden = false;
    chips.forEach(function (chip) { chip.setAttribute("role", "button"); });

    function scrollToList() {
      if (!list) return;
      var top = list.getBoundingClientRect().top + window.scrollY - bar.offsetHeight - 72;
      if (Math.abs(window.scrollY - top) > 4 && window.scrollY > top - 40) window.scrollTo({ top: top, behavior: smooth() });
    }
    function apply() {
      var words = (input ? input.value : "").trim().toLowerCase().split(/\s+/).filter(Boolean);
      var count = 0;
      groups.forEach(function (group) {
        var inCategory = active === "all" || group.getAttribute("data-group") === active;
        var visible = 0;
        $$("[data-service]", group).forEach(function (row) {
          var text = row.getAttribute("data-search") || "";
          var ok = inCategory && words.every(function (word) { return text.indexOf(word) !== -1; });
          row.hidden = !ok;
          if (ok) visible++;
        });
        group.hidden = visible === 0;
        count += visible;
      });
      chips.forEach(function (chip) {
        var on = chip.getAttribute("data-filter") === active;
        chip.classList.toggle("is-active", on);
        chip.setAttribute("aria-pressed", on ? "true" : "false");
      });
      if (empty) empty.hidden = count > 0;
      if (status) status.textContent = count + (count === 1 ? " treatment shown." : " treatments shown.");
    }
    function choose(value) {
      active = value;
      apply();
      if (history.replaceState) history.replaceState(null, "", value === "all" ? location.pathname + location.search : "#" + value);
    }

    chips.forEach(function (chip) {
      chip.addEventListener("click", function (e) {
        e.preventDefault();
        choose(chip.getAttribute("data-filter"));
        scrollToList();
      });
      chip.addEventListener("keydown", function (e) {
        if (e.key === " ") { e.preventDefault(); chip.click(); }
      });
    });
    if (input) input.addEventListener("input", debounce(apply, 120));
    if (reset) {
      reset.addEventListener("click", function () {
        if (input) input.value = "";
        choose("all");
        if (input) input.focus();
      });
    }

    var hash = location.hash.slice(1);
    var linked = chips.some(function (chip) { return chip.getAttribute("data-filter") === hash && hash !== "all"; });
    if (linked) active = hash;
    apply();
    if (linked) requestAnimationFrame(function () {
      if (!list) return;
      window.scrollTo({ top: list.getBoundingClientRect().top + window.scrollY - bar.offsetHeight - 72 });
    });
  }

  // Team page: pick a day to see who works then; the profiles below follow along.
  function initWhosIn() {
    var box = $("[data-whos-in]");
    if (!box) return;
    var radios = $$("input[name='whos-in-day']", box);
    var rows = $$("li[data-days]", box);
    var profiles = $$(".profile[data-days]");

    function works(el, day) { return (el.getAttribute("data-days") || "").split(",").indexOf(day) !== -1; }
    function update(highlight) {
      var checked = radios.filter(function (radio) { return radio.checked; })[0];
      radios.forEach(function (radio) { radio.closest(".day-chip").classList.toggle("is-checked", radio.checked); });
      if (!checked) return;
      var day = checked.value;
      rows.forEach(function (row) { row.hidden = !works(row, day); });
      if (!highlight) return;
      profiles.forEach(function (profile) {
        var on = works(profile, day);
        profile.classList.toggle("is-dimmed", !on);
        profile.classList.toggle("is-match", on);
      });
    }
    radios.forEach(function (radio) { radio.addEventListener("change", function () { update(true); }); });
    update(false);
  }

  // Booking page: the summary card shows a photo for the chosen treatment's category.
  function initSummaryPhoto() {
    var box = $("[data-summary-photo]");
    var form = $("[data-booking]");
    if (!box || !form) return;
    var img = $("[data-summary-photo-img]", box);
    var tag = $("[data-summary-photo-tag]", box);

    function update() {
      var input = $("input[name='service']:checked", form);
      var src = input && input.getAttribute("data-photo");
      if (!src) { box.hidden = true; return; }
      if (tag) tag.textContent = input.getAttribute("data-category") || "";
      if (img.getAttribute("src") === src) { box.hidden = false; return; }
      img.classList.add("is-swapping");
      var preload = new Image();
      preload.onload = preload.onerror = function () {
        img.src = src;
        box.hidden = false;
        requestAnimationFrame(function () { img.classList.remove("is-swapping"); });
      };
      preload.src = src;
    }
    form.addEventListener("change", function (e) { if (e.target.name === "service") update(); });
    update();
  }

  // Booking confirmed: a short burst of confetti in the clinic's colors, once per booking.
  function initCelebrate() {
    var card = $("[data-celebrate]");
    if (!card || reducedMotion()) return;
    var key = "celebrated:" + location.pathname;
    try {
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, "1");
    } catch (err) { /* private mode: celebrate anyway */ }

    var canvas = document.createElement("canvas");
    var ctx = canvas.getContext && canvas.getContext("2d");
    if (!ctx) return;
    canvas.className = "confetti";
    canvas.setAttribute("aria-hidden", "true");
    document.body.appendChild(canvas);
    var ratio = Math.min(window.devicePixelRatio || 1, 2);
    var width = window.innerWidth, height = window.innerHeight;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    ctx.scale(ratio, ratio);

    var origin = ($(".confirm-icon", card) || card).getBoundingClientRect();
    var ox = origin.left + origin.width / 2, oy = origin.top + origin.height / 2;
    var colors = ["#1f4d40", "#2f6f5e", "#b7834d", "#e8c48f", "#d4e5dc", "#f2e2cc"];
    var pieces = [];
    for (var i = 0; i < 150; i++) {
      var angle = -Math.PI / 2 + (Math.random() - 0.5) * Math.PI * 1.4;
      var speed = 6 + Math.random() * 10;
      pieces.push({
        x: ox, y: oy, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
        size: 6 + Math.random() * 6, spin: (Math.random() - 0.5) * 0.35, turn: Math.random() * Math.PI,
        color: colors[i % colors.length], round: Math.random() < 0.3
      });
    }
    var start = null, DURATION = 2800;
    function frame(now) {
      if (start === null) start = now;
      var t = now - start;
      ctx.clearRect(0, 0, width, height);
      ctx.globalAlpha = t > DURATION - 800 ? Math.max(0, (DURATION - t) / 800) : 1;
      pieces.forEach(function (p) {
        p.vy += 0.3;
        p.vx *= 0.986;
        p.vy *= 0.986;
        p.x += p.vx;
        p.y += p.vy;
        p.turn += p.spin;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.turn);
        ctx.fillStyle = p.color;
        if (p.round) {
          ctx.beginPath();
          ctx.arc(0, 0, p.size / 2, 0, Math.PI * 2);
          ctx.fill();
        } else {
          ctx.fillRect(-p.size / 2, -p.size / 3, p.size, p.size * 0.66);
        }
        ctx.restore();
      });
      if (t < DURATION) requestAnimationFrame(frame);
      else canvas.remove();
    }
    setTimeout(function () { requestAnimationFrame(frame); }, 450);
  }

  function run(fn) {
    try {
      fn();
      return true;
    } catch (err) {
      if (window.console) console.error(err);
      return false;
    }
  }

  // Photos and reveals are prepared before .fx switches their hidden states on.
  if (run(initPhotos) && run(initReveal)) docEl.classList.add("fx");
  [
    initScrollUI, initSpotlight, initTilt, initParallax, initScrollFades, initRotator, initCountUp, initTabs, initCompare,
    initQuotes, initGallery, initOpenStatus, initFaq, initServiceFilter, initWhosIn, initSummaryPhoto, initCelebrate
  ].forEach(run);
})();
