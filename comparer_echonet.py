"""Compare les FEVG d'EchoSight (rangées dans Orthanc) aux FEVG des cardiologues de Stanford.

Mettez references_echonet.csv (fourni avec les examens EchoNet) dans ce dossier, puis lancez COMPARER_ECHONET.bat.
Résultat : un tableau à l'écran et le fichier comparaison_echonet.csv.
"""
import csv, json, os, re, sys, urllib.request, base64

DOSSIER = os.path.dirname(os.path.abspath(__file__))
REG = {"orthanc": "http://localhost:8042", "utilisateur": "", "mot_de_passe": ""}
if os.path.exists(os.path.join(DOSSIER, "reglages.json")):
    REG.update(json.load(open(os.path.join(DOSSIER, "reglages.json"), encoding="utf-8")))

def orthanc(chemin):
    req = urllib.request.Request(REG["orthanc"].rstrip("/") + chemin)
    if REG.get("utilisateur"):
        jeton = base64.b64encode(f"{REG['utilisateur']}:{REG['mot_de_passe']}".encode()).decode()
        req.add_header("Authorization", "Basic " + jeton)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def nombre(motif, texte):
    m = re.search(motif, texte or "")
    return float(m.group(1)) if m else None

ref_csv = os.path.join(DOSSIER, "references_echonet.csv")
if not os.path.exists(ref_csv):
    sys.exit("references_echonet.csv introuvable : copiez-le dans le dossier CoeurScan_Orthanc.")
refs = {r["PatientID"]: r for r in csv.DictReader(open(ref_csv, encoding="utf-8"))}

lignes = []
for e in orthanc("/studies?expand"):
    pid = e.get("PatientMainDicomTags", {}).get("PatientID", "")
    if pid not in refs: continue
    r = refs[pid]; res = None
    for s in orthanc(f"/studies/{e['ID']}/series?expand"):
        if re.match(r"(EchoSight|CoeurScan) IA", s["MainDicomTags"].get("SeriesDescription", "")) and s["Instances"]:
            res = orthanc(f"/instances/{s['Instances'][-1]}/simplified-tags").get("ImageComments", "")
    principale = nombre(r"IA : FEVG ([\d.]+)", res)
    lignes.append(dict(video=r["video"], fevg_stanford=float(r["fevg_stanford"]), echosight=principale,
                       film_v7=nombre(r"film v7 ([\d.]+)", res), contours_v6=nombre(r"contours v6 ([\d.]+)", res),
                       v7_sur_kaggle=float(r["v7_sur_kaggle"]) if r.get("v7_sur_kaggle") else None,
                       alerte_echosight=("ALERTE" in res) if res else None))

lignes.sort(key=lambda l: l["fevg_stanford"])
f = lambda x: "   -  " if x is None else f"{x:5.1f}"
print(f"\n{'Video':10s} {'Stanford':>8s} {'EchoSight':>9s} {'film v7':>8s} {'contours v6':>11s} {'v7 Kaggle':>9s}  ecart")
for l in lignes:
    ecart = "" if l["echosight"] is None else f"{l['echosight'] - l['fevg_stanford']:+5.1f}"
    print(f"{l['video']:10s} {f(l['fevg_stanford']):>8s} {f(l['echosight']):>9s} {f(l['film_v7']):>8s} {f(l['contours_v6']):>11s} {f(l['v7_sur_kaggle']):>9s}  {ecart}")

faits = [l for l in lignes if l["echosight"] is not None]
print(f"\n{len(faits)} examens analyses sur {len(refs)} prevus.")
if faits:
    err = [abs(l["echosight"] - l["fevg_stanford"]) for l in faits]
    print(f"Erreur moyenne d'EchoSight : {sum(err) / len(err):.1f} points (mediane {sorted(err)[len(err) // 2]:.1f}).")
    v7 = [abs(l["film_v7"] - l["fevg_stanford"]) for l in faits if l["film_v7"] is not None]
    v6 = [abs(l["contours_v6"] - l["fevg_stanford"]) for l in faits if l["contours_v6"] is not None]
    if v7: print(f"  film v7 seul     : {sum(v7) / len(v7):.1f} points")
    if v6: print(f"  contours v6 seuls: {sum(v6) / len(v6):.1f} points")
    reduites = [l for l in faits if l["fevg_stanford"] < 40]
    if reduites:
        vues = sum(1 for l in reduites if l["alerte_echosight"])
        print(f"FEVG < 40 % reperees par l'alerte : {vues} sur {len(reduites)}.")
    kag = [abs(l["film_v7"] - l["v7_sur_kaggle"]) for l in faits if l["film_v7"] is not None and l["v7_sur_kaggle"] is not None]
    if kag: print(f"Ecart moyen entre le v7 de cet ordinateur et celui de Kaggle : {sum(kag) / len(kag):.1f} points (attendu : proche de 0).")

with open(os.path.join(DOSSIER, "comparaison_echonet.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(lignes[0].keys()) if lignes else ["video"]); w.writeheader(); w.writerows(lignes)
print("\nTableau enregistre dans comparaison_echonet.csv")
