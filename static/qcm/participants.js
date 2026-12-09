/* Mise à jour temps réel de la grille des participants (T13).
 *
 * Interroge `.../participants/etat/` et bascule chaque vignette au vert dès
 * qu'un élève rejoint la séance, sans rechargement de page.
 */
(function () {
  "use strict";

  var racine =
    document.getElementById("pre-seance") || document.getElementById("pilotage");
  if (!racine || !racine.dataset.etatUrl) {
    return;
  }

  var INTERVALLE = 2000;
  var compteurConnectes = document.getElementById("compteur-connectes");
  var compteurTotal = document.getElementById("compteur-total");
  var prochain = null;

  function vignette(pk) {
    return racine.querySelector('[data-participant="' + String(pk) + '"]');
  }

  function appliquer(ligne) {
    var element = vignette(ligne.pk);
    if (!element) {
      return;
    }
    var connecte = Boolean(ligne.connecte);
    var precedent = element.dataset.connecte === "true";
    if (connecte === precedent) {
      return;
    }
    element.dataset.connecte = connecte ? "true" : "false";
    element.classList.toggle("vignette-participant--connecte", connecte);
    var etat = element.querySelector('[data-role="etat"]');
    if (etat) {
      etat.textContent = connecte ? "Connecté" : "En attente";
    }
  }

  function rafraichir() {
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
        (payload.participants || []).forEach(appliquer);
        if (compteurConnectes) {
          compteurConnectes.textContent = String(payload.connectes);
        }
        if (compteurTotal) {
          compteurTotal.textContent = String(payload.total);
        }
      })
      .catch(function () {
        /* Silencieux : le prochain cycle réessaiera. */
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
    prochain = window.setTimeout(rafraichir, INTERVALLE);
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) {
      rafraichir();
    }
  });

  rafraichir();
})();
