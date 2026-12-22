# -*- coding: utf-8 -*-
"""
CoeurScan <-> Orthanc : le connecteur
=====================================

Ce petit programme fait deux choses sur cet ordinateur :

1. Il ouvre CoeurScan à l'adresse  http://localhost:8050  (dans Firefox ou Edge).
   CoeurScan y voit la liste des patients d'Orthanc et charge les modèles v6 tout seul.

2. Il surveille Orthanc : chaque nouvelle échographie cardiaque qui arrive est analysée
   automatiquement (5 modèles v6, méthode de Simpson), et le résultat est rangé dans
   l'examen du patient : une image « CoeurScan IA » avec le contour et la FEVG,
   et l'étiquette « coeurscan_fait ».

Lancement : double-clic sur LANCER_CoeurScan.bat  (ou :  python connecteur_coeurscan.py)
Arrêt     : fermer la fenêtre noire.

Outil de recherche et d'apprentissage, pas un dispositif médical.
"""
import base64, io, json, math, os, re, sys, threading, time, traceback, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Lancé sans « Anaconda Prompt » (service Windows) : on ajoute les dossiers de DLL d'Anaconda,
# sinon numpy et scipy peuvent refuser de se charger.
if os.name == "nt":
    _racine = os.path.dirname(sys.executable)
    for _d in ("", "Library\\mingw-w64\\bin", "Library\\usr\\bin", "Library\\bin", "Scripts"):
        _c = os.path.join(_racine, _d)
        if os.path.isdir(_c):
            os.environ["PATH"] = _c + os.pathsep + os.environ.get("PATH", "")
            try: os.add_dll_directory(_c)
            except Exception: pass

import numpy as np

DOSSIER = os.path.dirname(os.path.abspath(__file__))
REGLAGES = {
    "orthanc": "http://localhost:8042",      # adresse d'Orthanc
    "utilisateur": "", "mot_de_passe": "",   # seulement si Orthanc demande un mot de passe
    "port": 8050,                            # CoeurScan s'ouvre sur http://localhost:8050
    "analyse_automatique": True,
    "analyser_les_examens_deja_presents": True,
    "intervalle_secondes": 5,
}
p = os.path.join(DOSSIER, "reglages.json")
if os.path.exists(p):
    REGLAGES.update(json.load(open(p, encoding="utf-8")))

ETIQUETTE_FAIT = "coeurscan_fait"
TAILLE = 384
# Réglages des modèles v6 (sortie Kaggle infos_modele_echo_v6.json) ; remplacés par le fichier s'il est dans modeles/
INFOS = {
    "version": "v6", "taille_entree": 384,
    "etalonnage_fevg": {"pente": 0.7533, "origine": 6.718},              # biplan (4 + 2 cavités), appris sur CAMUS
    "etalonnage_fevg_monoplan": {"pente": 0.4769, "origine": 31.559, "base": "axe"},  # 4 cavités seule, appris sur Stanford VAL
    "seuil_alerte_fevg_basse": 43.5, "seuil_alerte_monoplan": 52.5,
}
for f in ("infos_modele_echo_v6.json", "infos_modele.json"):
    q = os.path.join(DOSSIER, "modeles", f)
    if os.path.exists(q):
        INFOS.update(json.load(open(q, encoding="utf-8"))); break


# Modèle vidéo v7 (R(2+1)D-18) : lit le film 4 cavités et donne directement la FEVG
DOSSIER_VIDEO = os.path.join(DOSSIER, "modeles_video")
INFOS_V7 = {"frames": 32, "periode": 2, "pas_test": 16, "seuil_alerte": 46.0,
            "moyenne_pixels": [32.101, 32.339, 32.722], "ecart_type_pixels": [47.620, 47.667, 47.966],
            "etalonnage": {"pente": 1.0, "origine": 0.0}}
_q = os.path.join(DOSSIER_VIDEO, "infos_modele_v7.json")
if os.path.exists(_q):
    INFOS_V7.update(json.load(open(_q, encoding="utf-8")))


def journal(*m):
    print(time.strftime("%H:%M:%S"), *m, flush=True)


# ------------------------------------------------------------------ Orthanc
def orthanc(chemin, methode="GET", corps=None, type_contenu=None, brut=False):
    url = REGLAGES["orthanc"].rstrip("/") + chemin
    req = urllib.request.Request(url, data=corps, method=methode)
    if type_contenu: req.add_header("Content-Type", type_contenu)
    if REGLAGES["utilisateur"]:
        jeton = base64.b64encode(f'{REGLAGES["utilisateur"]}:{REGLAGES["mot_de_passe"]}'.encode()).decode()
        req.add_header("Authorization", "Basic " + jeton)
    with urllib.request.urlopen(req, timeout=60) as r:
        d = r.read()
    if brut: return d
    return json.loads(d) if d else None


def vue_et_phase(description):
    """'4 cavites - coeur plein (ED)' -> ('4CH', 'ED'). Reconnaît aussi 4CH/2CH, A4C/A2C, ED/ES, diastole/systole."""
    d = (description or "").upper().replace("-", " ").replace("_", " ")
    vue = "4CH" if re.search(r"4\s*CAV|4CH|A4C|APICAL 4|4 CHAMBER", d) else "2CH" if re.search(r"2\s*CAV|2CH|A2C|APICAL 2|2 CHAMBER", d) else None
    phase = "ED" if re.search(r"\bED\b|\(ED\)|DIASTOL|PLEIN", d) else "ES" if re.search(r"\bES\b|\(ES\)|SYSTOL|CONTRACT", d) else None
    return vue, phase


def images_de_l_etude(etude_id):
    """Renvoie {('4CH','ED'): (image float32 h×w, espacement (mm,mm), id instance), ...} pour les séries d'une seule image."""
    sortie = {}
    for s in orthanc(f"/studies/{etude_id}/series?expand"):
        vue, phase = vue_et_phase(s["MainDicomTags"].get("SeriesDescription", ""))
        if not vue or not phase or not s["Instances"]: continue
        inst = s["Instances"][0]
        tags = orthanc(f"/instances/{inst}/simplified-tags")
        if int(tags.get("NumberOfFrames", "1") or 1) > 1: continue       # un film : on prend les images ED et ES séparées
        h, w = int(tags["Rows"]), int(tags["Columns"])
        bits, spp = int(tags.get("BitsAllocated", 8)), int(tags.get("SamplesPerPixel", 1))
        esp = [float(x) for x in str(tags.get("PixelSpacing", "0.308\\0.308")).split("\\")[:2]]
        try:
            raw = orthanc(f"/instances/{inst}/frames/0/raw", brut=True)
            a = np.frombuffer(raw, dtype=np.uint16 if bits == 16 else np.uint8)
            if a.size != h * w * spp: raise ValueError("image compressée")
            img = a.reshape(h, w, spp).mean(2) if spp > 1 else a.reshape(h, w)
        except Exception:
            from PIL import Image
            png = orthanc(f"/instances/{inst}/frames/0/image-uint8", brut=True)
            img = np.asarray(Image.open(io.BytesIO(png)).convert("L"))
        sortie[(vue, phase)] = (img.astype(np.float32), esp, inst)
    return sortie


def film_de_l_etude(etude_id):
    """Le film 4 cavités (série de plusieurs images) : tableau (T, h, w) uint8 et images par seconde, ou None."""
    for s in orthanc(f"/studies/{etude_id}/series?expand"):
        vue, _ = vue_et_phase(s["MainDicomTags"].get("SeriesDescription", ""))
        if vue != "4CH" or not s["Instances"]: continue
        inst = s["Instances"][0]
        tags = orthanc(f"/instances/{inst}/simplified-tags")
        n = int(tags.get("NumberOfFrames", "1") or 1)
        if n < 8: continue
        h, w, spp = int(tags["Rows"]), int(tags["Columns"]), int(tags.get("SamplesPerPixel", 1))
        images = []
        for i in range(n):
            raw = orthanc(f"/instances/{inst}/frames/{i}/raw", brut=True)
            a = np.frombuffer(raw, dtype=np.uint8)
            if a.size == h * w * spp:
                images.append(a.reshape(h, w, spp).mean(2) if spp > 1 else a.reshape(h, w))
            else:
                from PIL import Image
                png = orthanc(f"/instances/{inst}/frames/{i}/image-uint8", brut=True)
                images.append(np.asarray(Image.open(io.BytesIO(png)).convert("L")))
        ft = float(tags.get("FrameTime") or 0) or (1000.0 / float(tags.get("CineRate") or 50))
        return np.stack(images).astype(np.uint8), 1000.0 / ft
    return None


_SESSION_VIDEO = None


def session_video():
    global _SESSION_VIDEO
    if _SESSION_VIDEO is None:
        f = sorted(x for x in os.listdir(DOSSIER_VIDEO) if x.lower().endswith(".onnx")) if os.path.isdir(DOSSIER_VIDEO) else []
        if not f: return None
        import onnxruntime as ort
        _SESSION_VIDEO = ort.InferenceSession(os.path.join(DOSSIER_VIDEO, f[0]), providers=["CPUExecutionProvider"])
        journal(f"Modèle vidéo chargé : {f[0]}")
    return _SESSION_VIDEO


def preparer_film(film, fps):
    """Comme EchoNet : cadre serré sur le cône, 112 × 112, 3 canaux, environ 50 images/s.
    Un film court (CAMUS : seulement du cœur plein au cœur contracté) est complété en aller-retour."""
    from PIL import Image
    if film.shape[1:] != (112, 112):          # un film déjà au format EchoNet (112 × 112) est gardé tel quel
        m = film.max(0) > 10
        ys, xs = np.nonzero(m)
        if len(ys): film = film[:, ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    petit = np.stack([np.asarray(Image.fromarray(f).resize((112, 112), Image.BILINEAR)) for f in film])
    if fps and abs(fps - 50) > 3:   # rééchantillonnage à 50 images/s
        idx = np.round(np.arange(0, len(petit), fps / 50.0)).astype(int); petit = petit[idx[idx < len(petit)]]
    besoin = (INFOS_V7["frames"] - 1) * INFOS_V7["periode"] + 1 + INFOS_V7["pas_test"] * 3
    seq = list(range(len(petit)))
    aller_retour = seq + seq[-2:0:-1] if len(seq) > 2 else seq
    idx = []
    while len(idx) < besoin: idx += aller_retour
    un_morceau = (INFOS_V7["frames"] - 1) * INFOS_V7["periode"] + 1      # 63 images ≈ un battement
    return petit[np.array(idx)], len(petit) < un_morceau


def fevg_video(film, fps):
    s = session_video()
    if s is None: return None
    v, complete = preparer_film(film, fps)
    F, P, pas = INFOS_V7["frames"], INFOS_V7["periode"], INFOS_V7["pas_test"]
    moy = np.array(INFOS_V7["moyenne_pixels"], np.float32); et = np.array(INFOS_V7["ecart_type_pixels"], np.float32)
    portee = max(1, len(v) - (F - 1) * P)
    preds = []
    nom = s.get_inputs()[0].name
    for d in range(0, portee, pas):
        clip = v[d + P * np.arange(F)].astype(np.float32)[..., None].repeat(3, -1)       # (T, 112, 112, 3)
        x = ((clip - moy) / et).transpose(3, 0, 1, 2)[None].astype(np.float32)            # (1, 3, T, 112, 112)
        preds.append(float(np.asarray(s.run(None, {nom: x})[0]).ravel()[0]))
    e = INFOS_V7["etalonnage"]
    f = e["pente"] * float(np.mean(preds)) + e["origine"]
    return {"fevg_video": f, "alerte_video": bool(f < INFOS_V7["seuil_alerte"]), "seuil_video": INFOS_V7["seuil_alerte"],
            "morceaux": len(preds), "film_complete": complete}


# ------------------------------------------------------------------ Calculs (identiques au notebook et à CoeurScan)
_SESSIONS = None


def sessions():
    global _SESSIONS
    if _SESSIONS is None:
        import onnxruntime as ort
        fichiers = sorted(f for f in os.listdir(os.path.join(DOSSIER, "modeles")) if f.lower().endswith(".onnx"))
        if not fichiers: raise RuntimeError("aucun modèle .onnx dans le dossier « modeles »")
        _SESSIONS = [ort.InferenceSession(os.path.join(DOSSIER, "modeles", f), providers=["CPUExecutionProvider"]) for f in fichiers]
        journal(f"{len(_SESSIONS)} modèle(s) chargé(s) : {', '.join(fichiers)}")
    return _SESSIONS


def normaliser(img):
    return ((img - img.mean()) / (img.std() + 1e-6)).astype(np.float32)


def _indices(entree, sortie):   # F.interpolate(bilinear, align_corners=False)
    s = np.maximum((np.arange(sortie) + 0.5) * entree / sortie - 0.5, 0)
    a = np.floor(s).astype(int)
    return np.minimum(a, entree - 1), np.minimum(a + 1, entree - 1), (s - a).astype(np.float32)


def redim(x, H, W):   # x : (c, h, w)
    c, h, w = x.shape
    y0, y1, wy = _indices(h, H); x0, x1, wx = _indices(w, W)
    haut = x[:, y0][:, :, x0] * (1 - wx) + x[:, y0][:, :, x1] * wx
    bas = x[:, y1][:, :, x0] * (1 - wx) + x[:, y1][:, :, x1] * wx
    return haut * (1 - wy[:, None]) + bas * wy[:, None]


def segmenter(img):
    h, w = img.shape
    x = redim(normaliser(img)[None], TAILLE, TAILLE)[None]       # (1,1,384,384)
    somme = 0
    for s in sessions():
        nom = s.get_inputs()[0].name
        for flip in (False, True):
            xi = x[..., ::-1].copy() if flip else x
            lo = s.run(None, {nom: xi})[0][0]
            lo = lo - lo.max(0, keepdims=True); p = np.exp(lo); p /= p.sum(0, keepdims=True)
            somme = somme + (p[..., ::-1] if flip else p)
    p = redim((somme / (2 * len(sessions()))).astype(np.float32), h, w)
    return nettoyer(p.argmax(0).astype(np.uint8))


def nettoyer(lab):
    from scipy import ndimage
    lv = lab == 1; z, n = ndimage.label(lv)
    if n <= 1: return lab
    t = ndimage.sum(lv, z, range(1, n + 1)); lab = lab.copy(); lab[lv & (z != np.argmax(t) + 1)] = 0
    return lab


def diametres(lab, esp, avec_oreillette=True, n=20):
    from scipy import ndimage
    ys, xs = np.nonzero(lab == 1)
    if len(ys) < 20: return None
    pts = np.stack([ys * esp[0], xs * esp[1]], 1)
    base = None
    if avec_oreillette and (lab == 3).any():
        front = (lab == 1) & ndimage.binary_dilation(lab == 3, iterations=2)
        if front.sum() >= 3:
            fy, fx = np.nonzero(front); base = np.array([fy.mean() * esp[0], fx.mean() * esp[1]])
    if base is None:                       # extrémité de l'axe principal
        c = pts.mean(0); a = pts - c
        A, Bv, C = (a[:, 0] ** 2).sum(), (a[:, 0] * a[:, 1]).sum(), (a[:, 1] ** 2).sum()
        th = 0.5 * math.atan2(2 * Bv, A - C); ax = np.array([math.cos(th), math.sin(th)])
        base = pts[np.argmin(a @ ax)]
    apex = pts[np.argmax(((pts - base) ** 2).sum(1))]
    axe = (apex - base) / (np.linalg.norm(apex - base) + 1e-9); perp = np.array([-axe[1], axe[0]])
    t = (pts - base) @ axe; pp = (pts - base) @ perp
    emin, fen = min(esp), max(esp)
    d = np.zeros(n)
    for k in range(n):
        c = (k + 0.5) * t.max() / n; sel = np.abs(t - c) <= fen
        if sel.any(): d[k] = pp[sel].max() - pp[sel].min() + emin
    return t.max() + emin, d, base, apex


def volume(c4, c2, avec_oreillette=True, n=20):
    r4 = diametres(*c4, avec_oreillette=avec_oreillette)
    if r4 is None: return float("nan")
    if c2 is not None:
        r2 = diametres(*c2, avec_oreillette=avec_oreillette)
        if r2 is not None:
            return math.pi / 4 * float((r4[1] * r2[1]).sum()) * max(r4[0], r2[0]) / n / 1000
    return math.pi / 4 * float((r4[1] ** 2).sum()) * r4[0] / n / 1000


def analyser_images(imgs):
    """imgs : {('4CH','ED'): (img, esp, id), ...} -> résultat (dict) et cartes."""
    if ("4CH", "ED") not in imgs or ("4CH", "ES") not in imgs:
        raise ValueError("il faut au moins les images 4 cavités ED et ES")
    biplan = ("2CH", "ED") in imgs and ("2CH", "ES") in imgs
    cles = [k for k in [("4CH", "ED"), ("4CH", "ES"), ("2CH", "ED"), ("2CH", "ES")] if k in imgs and (k[0] == "4CH" or biplan)]
    cartes = {k: segmenter(imgs[k][0]) for k in cles}
    if biplan:
        avec_or, et, seuil = True, INFOS["etalonnage_fevg"], INFOS["seuil_alerte_fevg_basse"]
    else:
        mono = INFOS.get("etalonnage_fevg_monoplan", INFOS["etalonnage_fevg"])
        avec_or, et, seuil = mono.get("base", "oreillette") != "axe", mono, INFOS.get("seuil_alerte_monoplan", INFOS["seuil_alerte_fevg_basse"])
    v = {}
    for ph in ("ED", "ES"):
        c4 = (cartes[("4CH", ph)], imgs[("4CH", ph)][1])
        c2 = (cartes[("2CH", ph)], imgs[("2CH", ph)][1]) if biplan else None
        v[ph] = volume(c4, c2, avec_oreillette=avec_or)
    brute = 100 * (v["ED"] - v["ES"]) / v["ED"]
    estimee = et["pente"] * brute + et["origine"]
    return dict(ved=float(v["ED"]), ves=float(v["ES"]), fevg_mesuree=float(brute), fevg=float(estimee), biplan=biplan,
                alerte=bool(estimee < seuil), seuil=seuil, modeles=len(sessions()), version=INFOS.get("version", "v6")), cartes


def categorie(f):
    return "normale" if f >= 50 else "légèrement réduite" if f > 40 else "réduite"


def image_resultat(imgs, cartes, r):
    """Image PNG : 4 cavités ED et ES avec le contour du ventricule gauche, et la FEVG."""
    from PIL import Image, ImageDraw, ImageFont
    from scipy import ndimage
    vues = []
    for k in [("4CH", "ED"), ("4CH", "ES"), ("2CH", "ED"), ("2CH", "ES")]:
        if k not in cartes: continue
        img = imgs[k][0]; lab = cartes[k]
        g = ((img - img.min()) / max(float(np.ptp(img)), 1e-6) * 255).astype(np.uint8)
        rgb = np.stack([g] * 3, -1)
        vg = lab == 1; bord = vg & ~ndimage.binary_erosion(vg, iterations=max(1, img.shape[1] // 250))
        rgb[bord] = [255, 60, 60]
        im = Image.fromarray(rgb); im.thumbnail((420, 420)); vues.append((k, im))
    larg = sum(v.size[0] for _, v in vues) + 12 * (len(vues) + 1); haut = max(v.size[1] for _, v in vues) + 150
    out = Image.new("RGB", (larg, haut), (16, 16, 20)); dr = ImageDraw.Draw(out)

    def police(t):
        for nom in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
            try: return ImageFont.truetype(nom, t)
            except OSError: pass
        return ImageFont.load_default()
    x = 12
    for (vue, ph), v in vues:
        out.paste(v, (x, 100)); dr.text((x, 78), f"{'4' if vue == '4CH' else '2'} cavités · {ph}", fill=(200, 200, 210), font=police(18)); x += v.size[0] + 12
    f, alerte = principale(r)
    coul = (90, 200, 140) if f >= 50 else (240, 180, 60) if f > 40 else (240, 90, 80)
    if video_fiable(r):
        dr.text((12, 12), f"EchoSight IA · FEVG {f:.0f} % ({categorie(f)}), lue sur le film (v7)" + ("  · ALERTE" if alerte else ""), fill=coul, font=police(30))
        dr.text((12, 50), f"Contours v6 (Simpson {'biplan' if r['biplan'] else 'monoplan'}) : {r['fevg']:.0f} % · VED {r['ved']:.0f} mL · VES {r['ves']:.0f} mL", fill=(200, 200, 210), font=police(18))
    else:
        dr.text((12, 12), f"EchoSight IA · FEVG estimée {f:.0f} % ({categorie(f)})" + ("  · ALERTE" if alerte else ""), fill=coul, font=police(30))
        v7 = f" · film v7 (court, indicatif) : {r['fevg_video']:.0f} %" if "fevg_video" in r else ""
        dr.text((12, 50), f"VED {r['ved']:.0f} mL · VES {r['ves']:.0f} mL · Simpson {'biplan' if r['biplan'] else 'monoplan'} · {r['modeles']} modèles{v7}", fill=(200, 200, 210), font=police(18))
    dr.text((12, haut - 30), "Outil de recherche, pas un dispositif médical : à faire valider par un cardiologue.", fill=(150, 150, 160), font=police(16))
    b = io.BytesIO(); out.save(b, "PNG"); return b.getvalue()


def video_fiable(r):
    """Le modèle v7 a appris sur des films de plusieurs battements : un film trop court, complété
    en aller-retour, le rend moins sûr. Dans ce cas, ce sont les contours v6 qui font foi."""
    return "fevg_video" in r and not r.get("film_complete")


def principale(r):
    """La FEVG mise en avant : celle du film (v7) quand le film est assez long, sinon celle des contours (v6)."""
    if video_fiable(r) or ("fevg_video" in r and not np.isfinite(r.get("fevg", float("nan")))):
        return r["fevg_video"], r["alerte_video"]
    return r["fevg"], r["alerte"]


def ranger_dans_orthanc(etude_id, png, r):
    f, alerte = principale(r)
    video = f"FEVG film v7 {r['fevg_video']:.1f} % ; " if "fevg_video" in r else ""
    texte = (f"EchoSight IA : FEVG {f:.1f} % ({categorie(f)}){' - ALERTE' if alerte else ''} ; {video}"
             f"contours v6 {r['fevg']:.1f} % ; VED {r['ved']:.0f} mL ; VES {r['ves']:.0f} mL ; "
             f"Simpson {'biplan' if r['biplan'] else 'monoplan'} ; outil de recherche, pas un dispositif medical")
    corps = {"Parent": etude_id, "Tags": {
        "Modality": "OT", "SeriesDescription": f"EchoSight IA - FEVG {f:.0f} %",
        "SeriesNumber": "900", "ImageComments": texte[:1000], "ConversionType": "WSD",
        "Manufacturer": "EchoSight (LOUPITA Tech)"},
        "Content": "data:image/png;base64," + base64.b64encode(png).decode()}
    orthanc("/tools/create-dicom", "POST", json.dumps(corps).encode(), "application/json")
    orthanc(f"/studies/{etude_id}/labels/{ETIQUETTE_FAIT}", "PUT", b"")


def analyser_etude(etude_id, forcer=False):
    e = orthanc(f"/studies/{etude_id}")
    if not forcer and ETIQUETTE_FAIT in e.get("Labels", []): return None
    imgs = images_de_l_etude(etude_id)
    if ("4CH", "ED") not in imgs or ("4CH", "ES") not in imgs: return None     # pas une écho apicale reconnue
    nom = e.get("PatientMainDicomTags", {}).get("PatientName", etude_id)
    journal(f"Analyse de {nom} ({len(imgs)} vues)…")
    t0 = time.time()
    r, cartes = analyser_images(imgs)
    try:
        fv = film_de_l_etude(etude_id)
        if fv is not None:
            rv = fevg_video(*fv)
            if rv: r.update(rv)
    except Exception as ex:
        journal("  modèle vidéo : erreur", ex)
    ranger_dans_orthanc(etude_id, image_resultat(imgs, cartes, r), r)
    f, alerte = principale(r)
    detail = (f" (film v7 ; contours v6 : {r['fevg']:.1f} %)" if video_fiable(r)
              else f" (contours v6 ; film court, v7 indicatif : {r['fevg_video']:.1f} %)" if "fevg_video" in r else "")
    journal(f"  {nom} : FEVG {f:.1f} %{detail}{' ALERTE' if alerte else ''} en {time.time() - t0:.0f} s -> rangé dans Orthanc")
    return r


def surveiller():
    deja = set()
    while True:                                   # au démarrage de l'ordinateur, Orthanc peut arriver après nous
        try:
            orthanc("/system"); break
        except Exception:
            journal("En attente d'Orthanc…"); time.sleep(15)
    if REGLAGES["analyser_les_examens_deja_presents"]:
        for eid in orthanc("/studies"):
            try:
                analyser_etude(eid)
            except Exception as ex:
                journal("  erreur :", ex)
            deja.add(eid)
    while True:
        try:
            depuis = orthanc("/changes?last")["Last"]; break
        except Exception:
            time.sleep(15)
    while True:
        try:
            ch = orthanc(f"/changes?since={depuis}&limit=100")
            for c in ch["Changes"]:
                if c["ChangeType"] == "StableStudy" and c["ID"] not in deja:
                    deja.add(c["ID"])
                    try:
                        analyser_etude(c["ID"])
                    except Exception as ex:
                        journal("  erreur :", ex)
            depuis = ch["Last"]
        except urllib.error.URLError as ex:
            journal("Orthanc ne répond pas :", ex.reason, "(nouvel essai dans 30 s)"); time.sleep(25)
        except Exception:
            traceback.print_exc()
        time.sleep(REGLAGES["intervalle_secondes"])


# ------------------------------------------------------------------ Serveur web : CoeurScan + passerelle vers Orthanc
class Passerelle(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _envoyer(self, code, corps, type_contenu="application/octet-stream"):
        self.send_response(code); self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(corps))); self.send_header("Cache-Control", "no-store"); self.end_headers()
        self.wfile.write(corps)

    def _traiter(self, methode):
        chemin = self.path.split("?")[0]
        try:
            if chemin in ("/", "/index.html"):
                return self._envoyer(200, open(os.path.join(DOSSIER, "CoeurScan_v6.html"), "rb").read(), "text/html; charset=utf-8")
            if chemin == "/manifest.json":          # permet d'ouvrir CoeurScan comme une vraie application
                m = {"name": "EchoSight · LOUPITA Tech", "short_name": "EchoSight", "start_url": "/",
                     "display": "standalone", "background_color": "#0A1F44", "theme_color": "#0B3D91",
                     "icons": [{"src": "/icones/coeurscan_192.png", "sizes": "192x192", "type": "image/png"},
                               {"src": "/icones/coeurscan_512.png", "sizes": "512x512", "type": "image/png"}]}
                return self._envoyer(200, json.dumps(m).encode(), "application/manifest+json")
            if chemin.startswith("/icones/") or chemin == "/favicon.ico":
                nom = "coeurscan.ico" if chemin == "/favicon.ico" else os.path.basename(chemin)
                f = os.path.join(DOSSIER, "icones", nom)
                if os.path.isfile(f):
                    typ = "image/x-icon" if nom.endswith(".ico") else "image/png"
                    return self._envoyer(200, open(f, "rb").read(), typ)
                return self._envoyer(404, b"absent", "text/plain")
            if chemin == "/modeles/liste.json":
                d = os.path.join(DOSSIER, "modeles")
                l = sorted(f for f in os.listdir(d) if f.lower().endswith(".onnx")) if os.path.isdir(d) else []
                return self._envoyer(200, json.dumps({"modeles": l, "infos": INFOS}).encode(), "application/json")
            if chemin.startswith("/modeles/"):
                nom = os.path.basename(chemin)
                f = os.path.join(DOSSIER, "modeles", nom)
                if nom.lower().endswith(".onnx") and os.path.exists(f):
                    return self._envoyer(200, open(f, "rb").read())
                return self._envoyer(404, b"absent", "text/plain")
            if chemin == "/coeurscan/video":         # FEVG lue sur le film d'une étude (modèle v7)
                q = dict(x.split("=", 1) for x in self.path.split("?", 1)[1].split("&")) if "?" in self.path else {}
                fv = film_de_l_etude(q.get("etude", ""))
                r = fevg_video(*fv) if fv is not None else None
                return self._envoyer(200, json.dumps(r or {}).encode(), "application/json")
            if chemin == "/coeurscan/analyser":       # analyse côté serveur d'une étude (bouton « Ranger dans Orthanc »)
                q = dict(x.split("=", 1) for x in self.path.split("?", 1)[1].split("&")) if "?" in self.path else {}
                r = analyser_etude(q.get("etude", ""), forcer=True)
                return self._envoyer(200, json.dumps(r or {}).encode(), "application/json")
            if chemin.startswith("/orthanc/"):
                n = int(self.headers.get("Content-Length") or 0)
                corps = self.rfile.read(n) if n else None
                cible = self.path[len("/orthanc"):]
                try:
                    d = orthanc(cible, methode, corps, self.headers.get("Content-Type"), brut=True)
                    d = d or b""
                    tc = ("application/json" if d[:1] in (b"{", b"[") else "image/png" if d[:4] == b"\x89PNG"
                          else "image/jpeg" if d[:2] == b"\xff\xd8" else "application/octet-stream")
                    return self._envoyer(200, d, tc)
                except urllib.error.HTTPError as ex:
                    return self._envoyer(ex.code, ex.read(), "application/json")
            self._envoyer(404, b"introuvable", "text/plain")
        except Exception as ex:
            traceback.print_exc()
            self._envoyer(500, str(ex).encode("utf-8"), "text/plain; charset=utf-8")

    def do_GET(self): self._traiter("GET")
    def do_POST(self): self._traiter("POST")
    def do_PUT(self): self._traiter("PUT")
    def do_DELETE(self): self._traiter("DELETE")


def mode_service():
    """--service : pas de fenêtre ni de navigateur ; tout est écrit dans journal_connecteur.txt."""
    chemin = os.path.join(DOSSIER, "journal_connecteur.txt")
    if os.path.exists(chemin) and os.path.getsize(chemin) > 5 * 2**20:
        os.replace(chemin, chemin + ".ancien")
    f = open(chemin, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = f


def principal():
    if "--service" in sys.argv:
        mode_service(); sys.argv.append("--sans-navigateur")
    print("=" * 66); print("  EchoSight <-> Orthanc  ·  outil de recherche, pas un dispositif médical"); print("=" * 66)
    try:
        s = orthanc("/system"); journal(f"Orthanc trouvé ({REGLAGES['orthanc']}, version {s.get('Version')})")
    except Exception as ex:
        journal(f"ATTENTION : Orthanc ne répond pas à {REGLAGES['orthanc']} ({ex}). Vérifiez qu'il est démarré.")
    try:
        sessions()
    except Exception as ex:
        journal("ATTENTION :", ex, "-> copiez les 5 fichiers unet_echo_v6_pli*.onnx dans le dossier « modeles ».")
    try:
        if session_video() is None:
            journal("Modèle vidéo v7 absent (dossier « modeles_video ») : seuls les contours v6 seront utilisés.")
    except Exception as ex:
        journal("ATTENTION : modèle vidéo illisible :", ex)
    if REGLAGES["analyse_automatique"]:
        threading.Thread(target=surveiller, daemon=True).start()
        journal("Analyse automatique : activée (chaque nouvelle écho apicale est analysée).")
    srv = ThreadingHTTPServer(("127.0.0.1", REGLAGES["port"]), Passerelle)
    adresse = f"http://localhost:{REGLAGES['port']}"
    journal(f"EchoSight est ouvert ici : {adresse}   (laissez cette fenêtre ouverte)")
    if "--sans-navigateur" not in sys.argv:
        try:
            import webbrowser; webbrowser.open(adresse)
        except Exception: pass
    srv.serve_forever()


if __name__ == "__main__":
    principal()
