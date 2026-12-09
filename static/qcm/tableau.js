/* Vue Tableau vidéoprojecteur (T14).
 *
 * Actualise le minuteur géant et le compteur de réponses ; recharge la page
 * lorsqu'une nouvelle étape démarre. Aucun contrôle de pilotage n'est présent.
 */
(function () {
  "use strict";

  var racine = document.getElementById("tableau");
  if (!racine) {
    return;
  }

  var INTERVALLE = 2000;
  var minuteur = document.getElementById("minuteur-tableau");
  var compteur = document.getElementById("compteur-reponses");
  var statut = racine.dataset.statut;
  var stepIndex = parseInt(racine.dataset.stepIndex, 10) || 0;
  var endsAt = racine.dataset.endsAt || "";
  var prochain = null;

  function echapper(texte) {
    return texte
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function rendreFormule(formule, displayMode) {
    if (!window.katex) {
      return echapper(formule);
    }
    try {
      return window.katex.renderToString(formule, {
        throwOnError: false,
        displayMode: Boolean(displayMode),
      });
    } catch (erreur) {
      return echapper(formule);
    }
  }

  function rendreTexteHtml(texte) {
    var motif =
      /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+?\$)/g;
    if (!motif.test(texte)) {
      return null;
    }
    var morceaux = texte.split(motif);
    var html = "";
    morceaux.forEach(function (morceau) {
      if (!morceau) {
        return;
      }
      if (/^\$\$[\s\S]+\$\$$/.test(morceau)) {
        html += rendreFormule(morceau.slice(2, -2), true);
      } else if (/^\\\[[\s\S]+\\\]$/.test(morceau)) {
        html += rendreFormule(morceau.slice(2, -2), true);
      } else if (/^\\\([\s\S]+\\\)$/.test(morceau)) {
        html += rendreFormule(morceau.slice(2, -2), false);
      } else if (/^\$[^$\n]+\$$/.test(morceau)) {
        html += rendreFormule(morceau.slice(1, -1), false);
      } else {
        html += echapper(morceau);
      }
    });
    return html;
  }

  function rendreMathematiques() {
    var elements = racine.querySelectorAll("[data-katex]");
    Array.prototype.forEach.call(elements, function (element) {
      var source = element.textContent || "";
      var html = rendreTexteHtml(source);
      if (html !== null) {
        element.innerHTML = html;
      }
    });
  }

  function afficherMinuteur() {
    if (!minuteur) {
      return;
    }
    if (statut !== "EN_COURS" || !endsAt) {
      minuteur.textContent = "--";
      minuteur.classList.remove("minuteur-tableau--alerte");
      return;
    }
    var restant = Math.max(0, Math.ceil((Date.parse(endsAt) - Date.now()) / 1000));
    minuteur.textContent = restant + " s";
    minuteur.classList.toggle("minuteur-tableau--alerte", restant <= 10);
  }

  function demarrerMinuteur() {
    afficherMinuteur();
    window.setInterval(afficherMinuteur, 250);
  }

  function appliquerEtat(payload) {
    if (!payload) {
      return;
    }
    if (payload.step_index !== stepIndex) {
      window.location.reload();
      return;
    }
    if (payload.statut !== statut) {
      // ATTENTE -> EN_COURS : la page doit afficher les questions.
      window.location.reload();
      return;
    }
    endsAt = payload.ends_at || "";
    afficherMinuteur();
    if (compteur) {
      compteur.textContent = String(payload.reponses) + " / " + String(payload.total);
    }
  }

  function interrogerEtat() {
    window
      .fetch(racine.dataset.etatUrl, {
        headers: { Accept: "application/json" },
        cache: "no-store",
      })
      .then(function (reponse) {
        if (!reponse.ok) {
          throw new Error("etat " + reponse.status);
        }
        return reponse.json();
      })
      .then(function (payload) {
        appliquerEtat(payload);
      })
      .catch(function () {
        /* Le prochain cycle réessaiera. */
      })
      .finally(function () {
        planifier();
      });
  }

  function planifier() {
    if (prochain) {
      window.clearTimeout(prochain);
    }
    if (document.hidden) {
      return;
    }
    prochain = window.setTimeout(interrogerEtat, INTERVALLE);
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) {
      interrogerEtat();
    }
  });

  rendreMathematiques();
  demarrerMinuteur();
  planifier();
  interrogerEtat();
})();
