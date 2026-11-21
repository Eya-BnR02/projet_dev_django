/*
 * visio.js — Visioconférence WebRTC (caméra, micro, enregistrement)
 * visio.js — WebRTC video call (camera, mic, recording)
 *
 * Schéma / Overview :
 *   1. getUserMedia()  → accès caméra + micro            / camera + mic access
 *   2. WebSocket       → signalisation (offer/answer/ICE) / signaling
 *   3. RTCPeerConnection → flux audio/vidéo peer-to-peer  / P2P media flow
 *   4. MediaRecorder   → enregistrement (recruteur seul)  / recording (recruiter only)
 *
 * Rôles / Roles : le RECRUTEUR crée l'« offer », le CANDIDAT répond (« answer »).
 */
(() => {
    "use strict";

    // ------------------------------------------------------------------
    // Configuration lue depuis les attributs data-* de salle.html
    // Config read from the data-* attributes of salle.html
    // ------------------------------------------------------------------
    const root = document.getElementById("visio-root");
    const cfg = {
        role: root.dataset.role,                  // "recruteur" ou "candidat"
        wsPath: root.dataset.wsPath,
        uploadUrl: root.dataset.uploadUrl,
        terminerUrl: root.dataset.terminerUrl,
        redirectUrl: root.dataset.redirectUrl,
        csrf: root.dataset.csrf,
    };
    const estRecruteur = cfg.role === "recruteur";

    // Serveurs STUN : permettent à chaque navigateur de découvrir son IP publique
    // (traversée de NAT). Pour des réseaux très restrictifs il faudrait un serveur
    // TURN (relais) — voir le README.
    // STUN servers: each browser discovers its public IP (NAT traversal).
    // Very restrictive networks would need a TURN relay server.
    const ICE_SERVERS = [{ urls: "stun:stun.l.google.com:19302" }];

    // ------------------------------------------------------------------
    // Éléments HTML / HTML elements
    // ------------------------------------------------------------------
    const localVideo = document.getElementById("localVideo");
    const remoteVideo = document.getElementById("remoteVideo");
    const remotePlaceholder = document.getElementById("remotePlaceholder");
    const statusBadge = document.getElementById("visio-status");
    const errorBox = document.getElementById("visio-error");
    const recNotice = document.getElementById("rec-notice");
    const recBadge = document.getElementById("recBadge");
    const btnMic = document.getElementById("btnMic");
    const btnCam = document.getElementById("btnCam");
    const btnRec = document.getElementById("btnRec");           // null côté candidat
    const btnTerminer = document.getElementById("btnTerminer"); // null côté candidat

    // ------------------------------------------------------------------
    // État / State
    // ------------------------------------------------------------------
    let localStream = null;   // ma caméra + mon micro / my camera + mic
    let remoteStream = null;  // la caméra + le micro de l'autre / the other's stream
    let pc = null;            // RTCPeerConnection
    let ws = null;            // WebSocket de signalisation / signaling socket
    let recorder = null;      // MediaRecorder
    let chunks = [];          // morceaux vidéo enregistrés / recorded video chunks
    let audioCtx = null;      // pour mixer les 2 voix / to mix both voices
    let termine = false;      // entretien terminé volontairement / ended on purpose

    // ------------------------------------------------------------------
    // Petits utilitaires d'affichage / Small UI helpers
    // ------------------------------------------------------------------
    function setStatus(texte, classe = "bg-secondary") {
        statusBadge.textContent = texte;
        statusBadge.className = "badge " + classe;
    }

    function showError(texte) {
        errorBox.textContent = texte;
        errorBox.classList.remove("d-none");
    }

    function send(objet) {
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify(objet));
        }
    }

    // ------------------------------------------------------------------
    // 1) Caméra + micro / Camera + mic
    // ------------------------------------------------------------------
    async function demarrer() {
        // getUserMedia exige HTTPS, sauf sur localhost / requires HTTPS except on localhost
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            showError("Votre navigateur ne permet pas l'accès à la caméra (HTTPS requis hors localhost).");
            setStatus("Erreur", "bg-danger");
            return;
        }

        try {
            localStream = await navigator.mediaDevices.getUserMedia({
                video: { width: { ideal: 1280 }, height: { ideal: 720 } },
                audio: { echoCancellation: true, noiseSuppression: true },
            });
        } catch (err) {
            // L'utilisateur a refusé, ou pas de caméra / user denied, or no camera
            showError("Impossible d'accéder à la caméra/au micro : " + err.name +
                      ". Autorisez-les dans la barre d'adresse puis rechargez la page.");
            setStatus("Erreur", "bg-danger");
            return;
        }

        localVideo.srcObject = localStream;
        btnMic.disabled = false;
        btnCam.disabled = false;
        if (btnTerminer) btnTerminer.disabled = false;

        setStatus("En attente de l'autre participant…", "bg-warning text-dark");
        ouvrirWebSocket();
    }

    // Couper / rétablir le micro ou la caméra sans couper la connexion
    // Mute / unmute mic or camera without closing the connection
    function basculerPiste(type, bouton, libelle) {
        const pistes = type === "audio" ? localStream.getAudioTracks() : localStream.getVideoTracks();
        if (!pistes.length) return;
        const active = !pistes[0].enabled;
        pistes.forEach((p) => (p.enabled = active));
        bouton.textContent = libelle + (active ? " activé" : " coupé");
        bouton.classList.toggle("btn-outline-dark", active);
        bouton.classList.toggle("btn-warning", !active);
    }
    btnMic.addEventListener("click", () => basculerPiste("audio", btnMic, "🎤 Micro :"));
    btnCam.addEventListener("click", () => basculerPiste("video", btnCam, "📷 Caméra :"));

    // ------------------------------------------------------------------
    // 2) WebSocket de signalisation / Signaling WebSocket
    // ------------------------------------------------------------------
    function ouvrirWebSocket() {
        const protocole = location.protocol === "https:" ? "wss" : "ws";
        ws = new WebSocket(`${protocole}://${location.host}${cfg.wsPath}`);

        // File d'attente : on traite les messages UN PAR UN dans l'ordre.
        // Sans ça, un message « candidate » pourrait être traité avant la fin du
        // traitement de l'« offer » → erreur WebRTC.
        // Queue: messages are handled one at a time, in order. Otherwise an ICE
        // candidate could be processed before the offer is fully set.
        let file = Promise.resolve();

        ws.onopen = () => send({ type: "hello" });

        ws.onmessage = (event) => {
            const msg = JSON.parse(event.data);
            file = file.then(() => traiterMessage(msg)).catch((e) => console.error("Signalisation :", e));
        };

        ws.onclose = (event) => {
            if (termine) return;
            if (event.code === 4401 || event.code === 4403) {
                showError("Accès refusé à cette salle d'entretien.");
            } else {
                showError("Connexion au serveur perdue. Rechargez la page.");
            }
            setStatus("Déconnecté", "bg-danger");
        };
    }

    async function traiterMessage(msg) {
        switch (msg.type) {
            case "hello":
                // L'autre participant vient d'arriver.
                // The other participant has just arrived.
                if (estRecruteur) {
                    await creerOffre();      // le recruteur lance l'appel / recruiter calls
                } else {
                    send({ type: "hello" }); // le candidat se signale en retour / candidate answers back
                }
                break;

            case "offer": // (côté candidat) / (candidate side)
                creerPeerConnection();
                await pc.setRemoteDescription(msg.sdp);
                const reponse = await pc.createAnswer();
                await pc.setLocalDescription(reponse);
                send({ type: "answer", sdp: pc.localDescription });
                break;

            case "answer": // (côté recruteur) / (recruiter side)
                if (pc) await pc.setRemoteDescription(msg.sdp);
                break;

            case "candidate": // candidat ICE = une « route réseau » possible
                if (pc && msg.candidate) {
                    try { await pc.addIceCandidate(msg.candidate); }
                    catch (e) { console.warn("ICE ignoré :", e); }
                }
                break;

            case "recording": // le recruteur a démarré/arrêté l'enregistrement
                recNotice.classList.toggle("d-none", !msg.active);
                break;

            case "end": // le recruteur a terminé l'entretien
                termine = true;
                fermerTout();
                alert("Le recruteur a mis fin à l'entretien. Merci !");
                window.location.href = cfg.redirectUrl;
                break;

            case "bye": // l'autre a quitté la page / the other left the page
                setStatus("L'autre participant a quitté", "bg-warning text-dark");
                remotePlaceholder.classList.remove("d-none");
                remotePlaceholder.textContent = "L'autre participant s'est déconnecté.";
                recNotice.classList.add("d-none");
                if (pc) { pc.close(); pc = null; }
                remoteVideo.srcObject = null;
                if (estRecruteur) {
                    btnRec.disabled = true;
                    // Si on enregistrait, on arrête proprement et on envoie le fichier.
                    if (recorder && recorder.state !== "inactive") await arreterEnregistrement();
                }
                break;
        }
    }

    // ------------------------------------------------------------------
    // 3) WebRTC (peer-to-peer)
    // ------------------------------------------------------------------
    function creerPeerConnection() {
        if (pc) pc.close(); // repartir de zéro si l'autre se reconnecte / fresh start on reconnect
        pc = new RTCPeerConnection({ iceServers: ICE_SERVERS });

        // J'envoie ma caméra + mon micro à l'autre / I send my camera + mic
        localStream.getTracks().forEach((piste) => pc.addTrack(piste, localStream));

        // Je reçois la caméra + le micro de l'autre / I receive the other's stream
        pc.ontrack = (event) => {
            remoteStream = event.streams[0];
            remoteVideo.srcObject = remoteStream;
            remotePlaceholder.classList.add("d-none");
        };

        // Chaque « route » trouvée est envoyée à l'autre via le WebSocket
        // Each network route found is sent to the other side via the WebSocket
        pc.onicecandidate = (event) => {
            if (event.candidate) send({ type: "candidate", candidate: event.candidate });
        };

        pc.onconnectionstatechange = () => {
            switch (pc.connectionState) {
                case "connected":
                    setStatus("Connecté", "bg-success");
                    if (btnRec) btnRec.disabled = false;
                    break;
                case "disconnected":
                    setStatus("Connexion instable…", "bg-warning text-dark");
                    break;
                case "failed":
                    setStatus("Échec de la connexion", "bg-danger");
                    showError("La connexion directe a échoué (réseau restrictif ?). Un serveur TURN serait nécessaire.");
                    break;
            }
        };
    }

    async function creerOffre() {
        creerPeerConnection();
        const offre = await pc.createOffer();
        await pc.setLocalDescription(offre);
        send({ type: "offer", sdp: pc.localDescription });
    }

    // ------------------------------------------------------------------
    // 4) Enregistrement (recruteur uniquement) / Recording (recruiter only)
    // ------------------------------------------------------------------
    function choisirFormat() {
        // Chrome/Firefox/Edge → webm ; Safari → mp4
        const formats = [
            "video/webm;codecs=vp9,opus",
            "video/webm;codecs=vp8,opus",
            "video/webm",
            "video/mp4",
        ];
        return formats.find((f) => MediaRecorder.isTypeSupported(f)) || "";
    }

    function demarrerEnregistrement() {
        if (!remoteStream) {
            alert("Attendez que le candidat soit connecté.");
            return;
        }

        // On enregistre la VIDÉO du candidat + l'AUDIO des deux (mixé).
        // Record the candidate's VIDEO + the AUDIO of both people (mixed).
        audioCtx = new AudioContext();
        const destination = audioCtx.createMediaStreamDestination();
        audioCtx.createMediaStreamSource(localStream).connect(destination);      // ma voix
        if (remoteStream.getAudioTracks().length) {
            audioCtx.createMediaStreamSource(remoteStream).connect(destination); // sa voix
        }
        const flux = new MediaStream([
            ...remoteStream.getVideoTracks(),
            ...destination.stream.getAudioTracks(),
        ]);

        const format = choisirFormat();
        recorder = new MediaRecorder(flux, format ? { mimeType: format } : undefined);
        chunks = [];
        recorder.ondataavailable = (e) => { if (e.data.size > 0) chunks.push(e.data); };
        recorder.start(1000); // un morceau par seconde / one chunk per second

        send({ type: "recording", active: true }); // prévient le candidat / notifies candidate
        recBadge.classList.remove("d-none");
        btnRec.textContent = "⏹ Arrêter l'enregistrement";
    }

    // Arrête l'enregistrement PUIS envoie le fichier au serveur Django.
    // Stops recording THEN uploads the file to the Django server.
    function arreterEnregistrement() {
        return new Promise((resolve) => {
            if (!recorder || recorder.state === "inactive") return resolve();

            recorder.onstop = async () => {
                const type = recorder.mimeType || "video/webm";
                const blob = new Blob(chunks, { type });
                chunks = [];
                recorder = null;
                if (audioCtx) { audioCtx.close(); audioCtx = null; }
                await envoyerEnregistrement(blob, type);
                resolve();
            };
            recorder.stop();

            send({ type: "recording", active: false });
            recBadge.classList.add("d-none");
            if (btnRec) btnRec.textContent = "⏺ Démarrer l'enregistrement";
        });
    }

    async function envoyerEnregistrement(blob, type) {
        const extension = type.includes("mp4") ? "mp4" : "webm";
        const formulaire = new FormData();
        formulaire.append("enregistrement", blob, `entretien.${extension}`);
        setStatus("Envoi de l'enregistrement…", "bg-info text-dark");
        try {
            const reponse = await fetch(cfg.uploadUrl, {
                method: "POST",
                body: formulaire,
                headers: { "X-CSRFToken": cfg.csrf }, // protection CSRF de Django
            });
            if (!reponse.ok) throw new Error("HTTP " + reponse.status);
            setStatus("Enregistrement sauvegardé ✔", "bg-success");
        } catch (e) {
            showError("L'envoi de l'enregistrement a échoué : " + e.message);
        }
    }

    if (btnRec) {
        btnRec.addEventListener("click", () => {
            if (recorder && recorder.state !== "inactive") arreterEnregistrement();
            else demarrerEnregistrement();
        });
    }

    // Terminer : stop enregistrement + upload → prévenir le candidat → clôturer
    // End: stop recording + upload → notify candidate → close the interview
    if (btnTerminer) {
        btnTerminer.addEventListener("click", async () => {
            if (!confirm("Terminer l'entretien pour les deux participants ?")) return;
            btnTerminer.disabled = true;
            await arreterEnregistrement();
            termine = true;
            send({ type: "end" });
            await fetch(cfg.terminerUrl, { method: "POST", headers: { "X-CSRFToken": cfg.csrf } });
            fermerTout();
            window.location.href = cfg.redirectUrl;
        });
    }

    // ------------------------------------------------------------------
    // Nettoyage / Cleanup
    // ------------------------------------------------------------------
    function fermerTout() {
        if (pc) { pc.close(); pc = null; }
        if (ws) ws.close();
        if (localStream) localStream.getTracks().forEach((p) => p.stop()); // éteint la LED caméra
    }

    // Avertit si on ferme l'onglet pendant un enregistrement (sinon il serait perdu)
    // Warn when closing the tab mid-recording (it would be lost)
    window.addEventListener("beforeunload", (e) => {
        if (recorder && recorder.state !== "inactive") {
            e.preventDefault();
            e.returnValue = "";
        }
    });
    window.addEventListener("pagehide", () => { if (!termine) fermerTout(); });

    demarrer();
})();
