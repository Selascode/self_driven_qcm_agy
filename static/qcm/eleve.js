/* Parcours élève : polling d'état, sélection A..F et file d'attente résiliente.
 *
 * Le téléphone ne reçoit jamais l'énoncé ni le texte des choix (`INV-SEC-01`).
 * Une soumission n'est confirmée à l'élève qu'après un accusé HTTP 200.
 */
(function () {
  "use strict";

  var app = document.getElementById("app-eleve");
  if (!app) {
    return;
  }

  var CLE_FILE = "qcm:file:" + app.dataset.codeSession + ":" + app.dataset.participant;
  var DELAIS_BACKOFF = [1000, 2000, 4000, 8000, 16000, 30000];
  var POLL_INTERVALLE = 1000;
  var NOMS_COULEURS = ["Bleu", "Rouge", "Vert", "Jaune/Or"];
  var LETTRES = "ABCDEF";

  var etat = {
    statut: app.dataset.statut || "ATTENTE",
    step_index: parseInt(app.dataset.stepIndex, 10) || 0,
    nb_choix: parseInt(app.dataset.nbChoix, 10) || 0,
    deja_repondu: app.dataset.dejaRepondu === "true",
    couleur_index: 0,
    couleur_hex: "#1D4ED8",
    symbole: "●",
    ends_at: app.dataset.endsAt || null,
    deja_affiche: app.dataset.dejaRepondu === "true",
    expire: false,
  };

  var selection = [];
  var envoiEnCours = false;
  var minuterie = null;
  var prochainPoll = null;

  var grille = document.getElementById("grille-choix");
  var zoneSelection = document.getElementById("zone-selection");
  var boutonValider = document.getElementById("valider-choix");
  var messageEtat = document.getElementById("message-etat");
  var messageStatut = document.getElementById("message-statut");
  var bandeauReseau = document.getElementById("bandeau-reseau");
  var minuteur = document.getElementById("minuteur");
  var badge = document.getElementById("badge-couleur");
  var symbole = document.getElementById("symbole-couleur");
  var libelle = document.getElementById("libelle-couleur");

  function jetonCsrf() {
    var champ = document.querySelector("input[name='csrfmiddlewaretoken']");
    return champ ? champ.value : "";
  }

  function nouvelIdClient() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return "c-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12);
  }

  function lireFile() {
    try {
      var brut = window.localStorage.getItem(CLE_FILE);
      var donnees = brut ? JSON.parse(brut) : [];
      return Array.isArray(donnees) ? donnees : [];
    } catch (erreur) {
      return [];
    }
  }

  function ecrireFile(file) {
    try {
      if (file.length === 0) {
        window.localStorage.removeItem(CLE_FILE);
      } else {
        window.localStorage.setItem(CLE_FILE, JSON.stringify(file));
      }
    } catch (erreur) {
      /* Stockage indisponible (navigation privée) : l'envoi reste en mémoire. */
    }
  }

  function afficherMessage(texte, visible, type) {
    if (!messageStatut) {
      return;
    }
    messageStatut.textContent = texte || "";
    messageStatut.hidden = !visible;
    messageStatut.classList.remove(
      "message-statut--succes",
      "message-statut--alerte",
      "message-statut--info"
    );
    if (type) {
      messageStatut.classList.add("message-statut--" + type);
    }
  }

  function afficherReseauHorsLigne(visible) {
    if (bandeauReseau) {
      bandeauReseau.hidden = !visible;
    }
  }

  function rafraichirBadge() {
    var index = etat.couleur_index;
    var nom = NOMS_COULEURS[index] || "Bleu";
    if (symbole) {
      symbole.textContent = etat.symbole || "●";
    }
    if (libelle) {
      libelle.textContent = nom;
    }
    if (badge) {
      badge.style.setProperty("--couleur-etape", etat.couleur_hex || "#1D4ED8");
      badge.setAttribute(
        "aria-label",
        "Votre couleur : " + nom + " — " + (etat.symbole || "●") + " (" + (etat.couleur_hex || "") + ")"
      );
    }
  }

  function majMinuteur() {
    if (!minuteur) {
      return;
    }
    if (etat.statut !== "EN_COURS" || !etat.ends_at) {
      minuteur.textContent = "--";
      return;
    }
    var restant = Math.max(0, Math.ceil((Date.parse(etat.ends_at) - Date.now()) / 1000));
    minuteur.textContent = restant + " s";
    minuteur.classList.toggle("minuteur-eleve__valeur--alerte", restant <= 10);
    if (restant === 0 && etat.statut === "EN_COURS" && !etat.expire) {
      etat.expire = true;
      afficherEtat();
    } else if (restant > 0) {
      etat.expire = false;
    }
  }

  function demarrerMinuteur() {
    if (minuterie) {
      window.clearInterval(minuterie);
    }
    majMinuteur();
    minuterie = window.setInterval(majMinuteur, 250);
  }

  function construireBoutons() {
    if (!grille) {
      return;
    }
    grille.textContent = "";
    selection = [];
    var nombre = Math.max(0, Math.min(etat.nb_choix, LETTRES.length));
    for (var index = 0; index < nombre; index += 1) {
      (function (rang) {
        var lettre = LETTRES.charAt(rang);
        var bouton = document.createElement("button");
        bouton.type = "button";
        bouton.className = "bouton-choix";
        bouton.dataset.lettre = lettre;
        bouton.setAttribute("aria-label", "Lettre " + lettre);
        bouton.setAttribute("aria-pressed", "false");
        bouton.textContent = lettre;
        bouton.addEventListener("click", function () {
          basculerLettre(lettre, bouton);
        });
        grille.appendChild(bouton);
      })(index);
    }
  }

  function basculerLettre(lettre, bouton) {
    var position = selection.indexOf(lettre);
    if (position >= 0) {
      selection.splice(position, 1);
      bouton.classList.remove("bouton-choix--selectionne");
      bouton.setAttribute("aria-pressed", "false");
    } else {
      selection.push(lettre);
      bouton.classList.add("bouton-choix--selectionne");
      bouton.setAttribute("aria-pressed", "true");
    }
  }

  function basculerZoneSelection(visible) {
    if (zoneSelection) {
      zoneSelection.hidden = !visible;
    }
    if (!visible) {
      afficherMessage("", false);
    }
  }

  function afficherEtat() {
    if (app.dataset) {
      app.dataset.statut = etat.statut;
    }
    if (messageEtat) {
      if (etat.statut === "ATTENTE") {
        messageEtat.textContent = "En attente du professeur";
      } else if (etat.statut === "PAUSE") {
        messageEtat.textContent = "Séance en pause";
      } else if (etat.statut === "TERMINEE") {
        messageEtat.textContent = "Séance terminée";
      } else {
        messageEtat.textContent = "À vous de jouer";
      }
    }
    rafraichirBadge();

    var tempsEcoule =
      etat.statut === "EN_COURS" &&
      Boolean(etat.ends_at) &&
      Date.parse(etat.ends_at) <= Date.now();
    var peutRepondre =
      etat.statut === "EN_COURS" &&
      !etat.deja_repondu &&
      etat.nb_choix > 0 &&
      !tempsEcoule;
    if (peutRepondre && !etat.deja_affiche) {
      if (grille && grille.children.length !== etat.nb_choix) {
        construireBoutons();
      }
      basculerZoneSelection(true);
    } else {
      basculerZoneSelection(false);
      if (etat.deja_repondu && etat.deja_affiche) {
        afficherMessage("Réponse enregistrée", true, "succes");
      } else if (etat.statut === "TERMINEE") {
        afficherMessage("Séance terminée", true, "info");
      } else if (etat.statut === "PAUSE") {
        afficherMessage("En attente de la reprise", true, "info");
      } else if (tempsEcoule) {
        afficherMessage("Temps écoulé", true, "alerte");
      }
    }
  }

  function appliquerEtat(payload) {
    if (!payload || typeof payload !== "object") {
      return;
    }
    etat.statut = payload.statut || etat.statut;
    etat.step_index = typeof payload.step_index === "number" ? payload.step_index : etat.step_index;
    etat.nb_choix = typeof payload.nb_choix === "number" ? payload.nb_choix : etat.nb_choix;
    etat.couleur_index = typeof payload.couleur_index === "number" ? payload.couleur_index : etat.couleur_index;
    etat.couleur_hex = payload.couleur_hex || etat.couleur_hex;
    etat.symbole = payload.symbole || etat.symbole;
    etat.ends_at = payload.ends_at || null;
    etat.deja_repondu = Boolean(payload.deja_repondu);
    if (!etat.deja_repondu) {
      etat.deja_affiche = false;
    }
    afficherEtat();
  }

  function interrogerEtat() {
    if (prochainPoll) {
      window.clearTimeout(prochainPoll);
    }
    window
      .fetch(app.dataset.etatUrl, { headers: { Accept: "application/json" }, cache: "no-store" })
      .then(function (reponse) {
        if (!reponse.ok) {
          throw new Error("etat " + reponse.status);
        }
        return reponse.json();
      })
      .then(function (payload) {
        afficherReseauHorsLigne(false);
        appliquerEtat(payload);
      })
      .catch(function () {
        afficherReseauHorsLigne(true);
      })
      .finally(function () {
        prochainPoll = window.setTimeout(interrogerEtat, POLL_INTERVALLE);
      });
  }

  function envoyer(element) {
    return window
      .fetch(app.dataset.soumissionUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          "X-CSRFToken": jetonCsrf(),
        },
        body: JSON.stringify(element.payload),
      })
      .then(function (reponse) {
        return reponse
          .json()
          .catch(function () {
            return {};
          })
          .then(function (corps) {
            return { statut: reponse.status, corps: corps };
          });
      });
  }

  function retirerDeLaFile(idClient) {
    var file = lireFile().filter(function (element) {
      return element.payload.id_client !== idClient;
    });
    ecrireFile(file);
  }

  function planifierNouvelEssai(element) {
    var file = lireFile();
    var cible = null;
    for (var index = 0; index < file.length; index += 1) {
      if (file[index].payload.id_client === element.payload.id_client) {
        cible = file[index];
        break;
      }
    }
    if (!cible) {
      cible = element;
      file.push(cible);
    }
    cible.tentatives = (cible.tentatives || 0) + 1;
    var delai = DELAIS_BACKOFF[Math.min(cible.tentatives - 1, DELAIS_BACKOFF.length - 1)];
    cible.prochain_essai = Date.now() + delai;
    ecrireFile(file);
    afficherReseauHorsLigne(true);
  }

  function traiterFile() {
    if (envoiEnCours) {
      return;
    }
    var file = lireFile();
    if (file.length === 0) {
      afficherReseauHorsLigne(false);
      return;
    }
    var maintenant = Date.now();
    var pret = null;
    for (var index = 0; index < file.length; index += 1) {
      if (!file[index].prochain_essai || file[index].prochain_essai <= maintenant) {
        pret = file[index];
        break;
      }
    }
    if (!pret) {
      return;
    }
    envoiEnCours = true;
    envoyer(pret)
      .then(function (resultat) {
        if (resultat.statut === 200) {
          retirerDeLaFile(pret.payload.id_client);
          etat.deja_repondu = true;
          etat.deja_affiche = true;
          afficherReseauHorsLigne(false);
          afficherMessage("Réponse enregistrée", true, "succes");
          basculerZoneSelection(false);
          interrogerEtat();
        } else if (resultat.statut === 409) {
          retirerDeLaFile(pret.payload.id_client);
          etat.deja_repondu = true;
          etat.deja_affiche = true;
          afficherMessage("Cette question a déjà été validée", true, "succes");
          basculerZoneSelection(false);
        } else if (resultat.statut === 410 || resultat.statut === 404) {
          retirerDeLaFile(pret.payload.id_client);
          afficherMessage("Temps écoulé", true, "alerte");
          basculerZoneSelection(false);
          interrogerEtat();
        } else if (resultat.statut === 400) {
          retirerDeLaFile(pret.payload.id_client);
          afficherMessage("Sélection refusée, recommencez", true, "alerte");
          basculerZoneSelection(true);
        } else {
          planifierNouvelEssai(pret);
        }
      })
      .catch(function () {
        planifierNouvelEssai(pret);
      })
      .finally(function () {
        envoiEnCours = false;
      });
  }

  function validerSelection() {
    if (selection.length === 0) {
      afficherMessage("Choisissez au moins une lettre", true, "alerte");
      return;
    }
    var payload = {
      step_index: etat.step_index,
      choix: selection.slice().sort(),
      id_client: nouvelIdClient(),
    };
    var element = { payload: payload, tentatives: 0, prochain_essai: 0 };
    var file = lireFile();
    file.push(element);
    ecrireFile(file);
    afficherMessage("Envoi en cours", true, "info");
    traiterFile();
  }

  function ecouterReseau() {
    window.addEventListener("online", function () {
      afficherReseauHorsLigne(false);
      traiterFile();
    });
    window.addEventListener("offline", function () {
      afficherReseauHorsLigne(true);
    });
    window.addEventListener("storage", function (evenement) {
      if (evenement.key === CLE_FILE) {
        traiterFile();
      }
    });
  }

  if (boutonValider) {
    boutonValider.addEventListener("click", validerSelection);
  }

  ecouterReseau();
  demarrerMinuteur();
  construireBoutons();
  afficherEtat();
  traiterFile();
  interrogerEtat();
  window.setInterval(traiterFile, 2000);
})();
