/* YourCut AI by Quantum — PWA statique, lecture seule, aucun backend.
   Source de données unique : demo-projects.json (fichier local).
   Aucune donnée n'est envoyée ; le rendu utilise textContent (pas d'innerHTML
   pour les données) afin d'éviter toute injection depuis le JSON. */
"use strict";

/* ---------- Fonctions pures (testables sous Node) ---------- */

function formatDuration(totalSeconds) {
  var s = Math.max(0, Math.round(Number(totalSeconds) || 0));
  var h = Math.floor(s / 3600);
  var m = Math.floor((s % 3600) / 60);
  var sec = s % 60;
  var mm = h > 0 ? String(m).padStart(2, "0") : String(m);
  var ss = String(sec).padStart(2, "0");
  return h > 0 ? h + ":" + mm + ":" + ss : mm + ":" + ss;
}

function isValidProject(p) {
  return Boolean(
    p && typeof p === "object" &&
    typeof p.id === "string" && p.id.length > 0 &&
    typeof p.title === "string" && p.title.length > 0 &&
    (p.format === "short" || p.format === "long") &&
    Number.isFinite(p.duration_s) && p.duration_s > 0 &&
    Array.isArray(p.tracks) && p.tracks.length > 0 &&
    p.tracks.every(function (t) {
      return t && typeof t.name === "string" && Array.isArray(t.clips) &&
        t.clips.every(function (c) {
          return c && typeof c.label === "string" &&
            Number.isFinite(c.start_s) && Number.isFinite(c.end_s) &&
            c.start_s >= 0 && c.end_s > c.start_s && c.end_s <= p.duration_s;
        });
    })
  );
}

function filterProjects(projects, query, filter) {
  var q = String(query || "").trim().toLowerCase();
  return (Array.isArray(projects) ? projects : []).filter(function (p) {
    if (!isValidProject(p)) return false;
    if (filter === "short" && p.format !== "short") return false;
    if (filter === "long" && p.format !== "long") return false;
    if (filter === "draft" && p.status !== "draft") return false;
    if (!q) return true;
    var haystack = (p.title + " " + (p.description || "") + " " +
      (p.status_label_fr || "")).toLowerCase();
    return haystack.indexOf(q) !== -1;
  });
}

function clipAtTime(project, timeS) {
  if (!isValidProject(project)) return null;
  var video = project.tracks.filter(function (t) { return t.kind === "video"; })[0];
  var track = video || project.tracks[0];
  var found = null;
  track.clips.forEach(function (c) {
    if (timeS >= c.start_s && timeS < c.end_s) found = c;
  });
  return found;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    formatDuration: formatDuration,
    isValidProject: isValidProject,
    filterProjects: filterProjects,
    clipAtTime: clipAtTime
  };
}

/* ---------- Application navigateur ---------- */

if (typeof document !== "undefined") {
  (function init() {
    var state = {
      projects: [],
      templates: [],
      filter: "all",
      query: "",
      selectedId: null,
      playing: false,
      timeS: 0,
      rafId: null,
      lastTick: null
    };

    function $(id) { return document.getElementById(id); }
    function el(tag, className, text) {
      var node = document.createElement(tag);
      if (className) node.className = className;
      if (text != null) node.textContent = text;
      return node;
    }

    /* ----- Snackbar ----- */
    var snackbarTimer = null;
    function showSnackbar(message) {
      var bar = $("snackbar");
      $("snackbar-text").textContent = message;
      bar.hidden = false;
      window.clearTimeout(snackbarTimer);
      snackbarTimer = window.setTimeout(function () { bar.hidden = true; }, 4500);
    }
    $("snackbar-close").addEventListener("click", function () {
      $("snackbar").hidden = true;
    });

    /* ----- Thème clair/sombre (système par défaut, choix mémorisé) ----- */
    function applyTheme(theme, announce) {
      document.documentElement.setAttribute("data-theme", theme);
      var btn = $("theme-btn");
      btn.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
      btn.setAttribute("aria-label", theme === "dark"
        ? "Passer au thème clair" : "Passer au thème sombre");
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute("content", theme === "dark" ? "#0b1222" : "#1d4ed8");
      try { window.localStorage.setItem("yourcut-theme", theme); } catch (e) { /* stockage indisponible */ }
      if (announce) showSnackbar(theme === "dark" ? "Thème sombre activé." : "Thème clair activé.");
    }
    var savedTheme = null;
    try { savedTheme = window.localStorage.getItem("yourcut-theme"); } catch (e) { savedTheme = null; }
    if (savedTheme === "dark" || savedTheme === "light") {
      applyTheme(savedTheme, false);
    } else if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
      applyTheme("dark", false);
    }
    $("theme-btn").addEventListener("click", function () {
      var current = document.documentElement.getAttribute("data-theme");
      applyTheme(current === "dark" ? "light" : "dark", true);
    });

    /* ----- Navigation entre vues ----- */
    var navItems = Array.prototype.slice.call(document.querySelectorAll(".nav-item"));
    function showView(name, focusMain) {
      navItems.forEach(function (item) {
        var active = item.getAttribute("data-view") === name;
        item.classList.toggle("is-active", active);
        if (active) item.setAttribute("aria-current", "page");
        else item.removeAttribute("aria-current");
      });
      ["projects", "timeline", "templates", "about"].forEach(function (view) {
        var section = $("view-" + view);
        var active = view === name;
        section.hidden = !active;
        section.classList.toggle("is-active", active);
      });
      if (name !== "timeline") stopPlayback();
      if (focusMain) $("main").focus({ preventScroll: true });
      window.scrollTo({ top: 0 });
    }
    navItems.forEach(function (item) {
      item.addEventListener("click", function () {
        showView(item.getAttribute("data-view"), false);
      });
    });

    /* ----- Cartes projets ----- */
    function projectCard(project) {
      var card = el("article", "project-card glass");

      var thumb = el("div", "project-thumb" + (project.format === "short" ? " is-short" : ""));
      thumb.setAttribute("aria-hidden", "true");
      thumb.appendChild(el("span", "thumb-format",
        (project.format === "short" ? "Short " : "Long ") + (project.aspect || "")));
      var play = el("span", "thumb-play");
      var disc = el("span", null, "▶");
      play.appendChild(disc);
      thumb.appendChild(play);
      thumb.appendChild(el("span", "thumb-duration", formatDuration(project.duration_s)));
      card.appendChild(thumb);

      card.appendChild(el("h2", "project-title", project.title));
      card.appendChild(el("p", "project-desc", project.description || ""));

      var meta = el("p", "project-meta-line");
      var pill = el("span", "status-pill",
        (project.status === "draft" ? "✎ " : "✓ ") + (project.status_label_fr || project.status || ""));
      meta.appendChild(pill);
      meta.appendChild(el("span", null, "Modifié le " + (project.updated_fr || "—")));
      meta.appendChild(el("span", null, project.resolution || ""));
      card.appendChild(meta);

      var btn = el("button", "btn btn-primary", "Ouvrir la timeline");
      btn.type = "button";
      btn.setAttribute("aria-label", "Ouvrir la timeline de « " + project.title + " » (lecture seule)");
      btn.addEventListener("click", function () {
        selectProject(project.id, true);
      });
      card.appendChild(btn);
      return card;
    }

    function renderProjects() {
      var grid = $("projects-grid");
      grid.textContent = "";
      var visible = filterProjects(state.projects, state.query, state.filter);
      visible.forEach(function (p) { grid.appendChild(projectCard(p)); });
      $("projects-empty").hidden = visible.length !== 0;
      $("projects-status").textContent = visible.length === 0
        ? "Aucun projet démo affiché."
        : visible.length + (visible.length > 1 ? " projets démo affichés" : " projet démo affiché") +
          " sur " + state.projects.length + " — lecture seule, données locales.";
    }

    $("search-input").addEventListener("input", function (event) {
      state.query = event.target.value;
      renderProjects();
    });
    Array.prototype.forEach.call(document.querySelectorAll(".chip"), function (chip) {
      chip.addEventListener("click", function () {
        state.filter = chip.getAttribute("data-filter");
        Array.prototype.forEach.call(document.querySelectorAll(".chip"), function (c) {
          var active = c === chip;
          c.classList.toggle("is-active", active);
          c.setAttribute("aria-pressed", active ? "true" : "false");
        });
        renderProjects();
      });
    });
    $("reset-filters").addEventListener("click", function () {
      state.query = "";
      $("search-input").value = "";
      document.querySelector('.chip[data-filter="all"]').click();
    });

    /* ----- Modèles ----- */
    function renderTemplates() {
      var grid = $("templates-grid");
      grid.textContent = "";
      state.templates.forEach(function (t) {
        if (!t || typeof t.name_fr !== "string") return;
        var card = el("article", "template-card glass");
        card.appendChild(el("div", "template-swatch", t.name_fr));
        card.appendChild(el("h2", "project-title", t.name_fr));
        card.appendChild(el("p", null, (t.category_fr || "Modèle") + " — " + (t.description_fr || "")));
        grid.appendChild(card);
      });
    }

    /* ----- Timeline ----- */
    function selectedProject() {
      var found = null;
      state.projects.forEach(function (p) {
        if (p.id === state.selectedId) found = p;
      });
      return found;
    }

    function renderTimeline() {
      var project = selectedProject();
      var tracksBox = $("tracks");
      var clipList = $("clip-list");
      var metaBox = $("project-meta");
      tracksBox.textContent = "";
      clipList.textContent = "";
      metaBox.textContent = "";

      if (!project) {
        $("timeline-lead").textContent = "Sélectionnez un projet démo pour voir ses pistes.";
        $("preview-title").textContent = "Aucun projet";
        $("preview-format").textContent = "";
        $("preview-clip").textContent = "";
        $("play-btn").disabled = true;
        $("scrub").disabled = true;
        return;
      }

      $("timeline-lead").textContent = "« " + project.title + " » — pistes et clips en lecture seule.";
      $("preview-title").textContent = project.title;
      $("preview-format").textContent =
        (project.format === "short" ? "Short vertical " : "Vidéo longue ") +
        (project.aspect || "") + " · " + (project.resolution || "");
      var preview = $("preview");
      preview.className = "preview " + (project.format === "short" ? "preview-tall" : "preview-wide");
      preview.setAttribute("aria-label",
        "Aperçu statique de « " + project.title + " », format " + (project.aspect || ""));

      project.tracks.forEach(function (track) {
        var row = el("div", "track");
        row.appendChild(el("span", "track-name", track.name));
        var lane = el("div", "track-lane");
        lane.setAttribute("aria-hidden", "true");
        track.clips.forEach(function (clip) {
          var block = el("span", "clip-block kind-" + (track.kind || "video"), clip.label);
          block.style.left = (clip.start_s / project.duration_s * 100) + "%";
          block.style.width = ((clip.end_s - clip.start_s) / project.duration_s * 100) + "%";
          block.title = clip.label + " · " + formatDuration(clip.start_s) +
            " → " + formatDuration(clip.end_s);
          lane.appendChild(block);
        });
        var head = el("span", "playhead");
        head.setAttribute("data-playhead", "true");
        lane.appendChild(head);
        row.appendChild(lane);
        tracksBox.appendChild(row);

        track.clips.forEach(function (clip) {
          var item = el("li");
          item.setAttribute("data-clip-start", String(clip.start_s));
          item.setAttribute("data-clip-end", String(clip.end_s));
          item.appendChild(el("span", "clip-track", track.name));
          item.appendChild(el("span", null, clip.label));
          item.appendChild(el("span", "clip-time",
            formatDuration(clip.start_s) + " → " + formatDuration(clip.end_s)));
          clipList.appendChild(item);
        });
      });

      [
        ["Titre", project.title],
        ["Format", (project.format === "short" ? "Short " : "Long ") + (project.aspect || "")],
        ["Résolution", project.resolution || "—"],
        ["Durée", formatDuration(project.duration_s)],
        ["État", project.status_label_fr || project.status || "—"],
        ["Modifié le", project.updated_fr || "—"],
        ["Moteur", project.engine || "—"],
        ["Pistes", String(project.tracks.length)],
        ["Accès", "Lecture seule (démo statique)"]
      ].forEach(function (pair) {
        var wrap = el("div");
        wrap.appendChild(el("dt", null, pair[0]));
        wrap.appendChild(el("dd", null, pair[1]));
        metaBox.appendChild(wrap);
      });

      $("play-btn").disabled = false;
      $("scrub").disabled = false;
      $("time-total").textContent = formatDuration(project.duration_s);
      updatePlayhead();
    }

    function updatePlayhead() {
      var project = selectedProject();
      if (!project) return;
      var ratio = Math.min(1, Math.max(0, state.timeS / project.duration_s));
      Array.prototype.forEach.call(document.querySelectorAll("[data-playhead]"), function (head) {
        head.style.left = (ratio * 100) + "%";
      });
      $("scrub").value = String(Math.round(ratio * 1000));
      $("time-current").textContent = formatDuration(state.timeS);
      var clip = clipAtTime(project, Math.min(state.timeS, project.duration_s - 0.001));
      $("preview-clip").textContent = clip ? "Clip : " + clip.label : "";
      Array.prototype.forEach.call($("clip-list").children, function (item) {
        var start = Number(item.getAttribute("data-clip-start"));
        var end = Number(item.getAttribute("data-clip-end"));
        item.classList.toggle("is-current", state.timeS >= start && state.timeS < end);
      });
    }

    function setPlaying(playing) {
      state.playing = playing;
      var btn = $("play-btn");
      btn.setAttribute("aria-pressed", playing ? "true" : "false");
      btn.setAttribute("aria-label", playing
        ? "Mettre l'aperçu en pause" : "Lire l'aperçu de la timeline");
      $("play-icon").firstElementChild.setAttribute("d",
        playing ? "M7 5h4v14H7V5Zm6 0h4v14h-4V5Z" : "M8 5v14l11-7L8 5Z");
    }
    function stopPlayback() {
      if (state.rafId) window.cancelAnimationFrame(state.rafId);
      state.rafId = null;
      state.lastTick = null;
      if (state.playing) setPlaying(false);
    }
    function tick(now) {
      var project = selectedProject();
      if (!project || !state.playing) return;
      if (state.lastTick == null) state.lastTick = now;
      var delta = (now - state.lastTick) / 1000;
      state.lastTick = now;
      /* Lecture d'aperçu accélérée pour les longs formats : 1 s réelle = durée/60. */
      var speed = Math.max(1, project.duration_s / 60);
      state.timeS += delta * speed;
      if (state.timeS >= project.duration_s) {
        state.timeS = project.duration_s;
        updatePlayhead();
        stopPlayback();
        showSnackbar("Fin de l'aperçu de « " + project.title + " ».");
        return;
      }
      updatePlayhead();
      state.rafId = window.requestAnimationFrame(tick);
    }
    $("play-btn").addEventListener("click", function () {
      var project = selectedProject();
      if (!project) return;
      if (state.playing) { stopPlayback(); return; }
      if (state.timeS >= project.duration_s) state.timeS = 0;
      setPlaying(true);
      state.lastTick = null;
      state.rafId = window.requestAnimationFrame(tick);
    });
    $("scrub").addEventListener("input", function (event) {
      var project = selectedProject();
      if (!project) return;
      state.timeS = Number(event.target.value) / 1000 * project.duration_s;
      updatePlayhead();
    });

    function selectProject(id, goToTimeline) {
      state.selectedId = id;
      state.timeS = 0;
      stopPlayback();
      renderTimeline();
      if (goToTimeline) {
        showView("timeline", false);
        var project = selectedProject();
        if (project) showSnackbar("« " + project.title + " » ouvert en lecture seule.");
      }
    }

    /* ----- Chargement des données démo (fichier statique local) ----- */
    function loadDemo() {
      return window.fetch("demo-projects.json", { cache: "no-cache" })
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(function (data) {
          state.projects = (Array.isArray(data.projects) ? data.projects : [])
            .filter(isValidProject);
          state.templates = Array.isArray(data.templates) ? data.templates : [];
          renderProjects();
          renderTemplates();
          if (state.projects.length > 0) selectProject(state.projects[0].id, false);
          else renderTimeline();
        })
        .catch(function () {
          $("projects-status").textContent =
            "Impossible de lire demo-projects.json. Servez ce dossier en HTTP " +
            "(par exemple : python3 -m http.server) plutôt qu'en file://.";
          showSnackbar("Projets démo illisibles : servez le dossier en HTTP local.");
        });
    }

    /* ----- PWA : installation + hors-ligne ----- */
    var deferredInstall = null;
    window.addEventListener("beforeinstallprompt", function (event) {
      event.preventDefault();
      deferredInstall = event;
      $("install-btn").hidden = false;
    });
    $("install-btn").addEventListener("click", function () {
      if (!deferredInstall) return;
      deferredInstall.prompt();
      deferredInstall.userChoice.then(function () {
        deferredInstall = null;
        $("install-btn").hidden = true;
      });
    });
    window.addEventListener("offline", function () {
      showSnackbar("Hors-ligne : la démo statique reste disponible.");
    });
    window.addEventListener("online", function () {
      showSnackbar("Connexion rétablie.");
    });
    if ("serviceWorker" in navigator &&
        (window.location.protocol === "https:" ||
         window.location.hostname === "localhost" ||
         window.location.hostname === "127.0.0.1")) {
      window.addEventListener("load", function () {
        navigator.serviceWorker.register("service-worker.js").catch(function () {
          /* Hors-ligne indisponible : la page reste utilisable en ligne. */
        });
      });
    }

    loadDemo();
  })();
}
