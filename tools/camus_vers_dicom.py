"""Convertit des patients CAMUS (NIfTI) en examens DICOM d'échographie, anonymisés, pour Orthanc."""
import os, sys, glob, zipfile, datetime
import numpy as np, nibabel as nib, pydicom
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import generate_uid, ExplicitVRLittleEndian

SRC = "/mnt/user-data/uploads/patients"
OUT = "/home/claude/camus_dicom"
os.makedirs(OUT, exist_ok=True)
US_SINGLE = "1.2.840.10008.5.1.4.1.1.6.1"   # Ultrasound Image Storage
US_MULTI = "1.2.840.10008.5.1.4.1.1.3.1"    # Ultrasound Multi-frame Image Storage

def lire(chemin):
    im = nib.load(chemin); a = np.asarray(im.dataobj, dtype=np.float32)
    z = im.header.get_zooms()
    a = np.clip(a, 0, 255).astype(np.uint8)
    if a.ndim == 2: a = a.T[None]                     # (1, lignes, colonnes), pointe du cœur en haut
    else: a = a.transpose(2, 1, 0)                    # (images, lignes, colonnes)
    return a, (float(z[1]), float(z[0]))              # espacement (lignes, colonnes) en mm

def ecrire(images, espacement, patient, etude, serie_uid, num_serie, description, chemin, temps_image_ms=None):
    meta = FileMetaDataset()
    multi = images.shape[0] > 1
    meta.MediaStorageSOPClassUID = US_MULTI if multi else US_SINGLE
    meta.MediaStorageSOPInstanceUID = generate_uid(); meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset(); ds.file_meta = meta; ds.preamble = b"\0" * 128
    ds.SOPClassUID, ds.SOPInstanceUID = meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID
    ds.PatientName = f"ANONYME^CAMUS{patient}"; ds.PatientID = f"CAMUS-{patient}"
    ds.PatientBirthDate = ""; ds.PatientSex = ""
    ds.PatientIdentityRemoved = "YES"; ds.DeidentificationMethod = "CAMUS (déjà anonymisé) ; identifiant remplacé"
    ds.StudyInstanceUID = etude["uid"]; ds.StudyID = patient; ds.AccessionNumber = f"ECHO{patient}"
    ds.StudyDate = etude["date"]; ds.StudyTime = "090000"
    ds.StudyDescription = "Echographie cardiaque transthoracique (CAMUS)"
    ds.ReferringPhysicianName = ""
    ds.SeriesInstanceUID = serie_uid; ds.SeriesNumber = num_serie; ds.SeriesDescription = description
    ds.Modality = "US"; ds.BodyPartExamined = "HEART"; ds.Manufacturer = "CAMUS dataset (Lyon) - demo CoeurScan"
    ds.InstanceNumber = 1; ds.ImageType = ["DERIVED", "PRIMARY"]
    ds.SamplesPerPixel = 1; ds.PhotometricInterpretation = "MONOCHROME2"
    ds.Rows, ds.Columns = int(images.shape[1]), int(images.shape[2])
    ds.BitsAllocated = 8; ds.BitsStored = 8; ds.HighBit = 7; ds.PixelRepresentation = 0
    ds.PixelSpacing = [f"{espacement[0]:.4f}", f"{espacement[1]:.4f}"]
    if multi:
        ds.NumberOfFrames = int(images.shape[0]); ds.FrameIncrementPointer = (0x0018, 0x1063)
        ds.FrameTime = f"{temps_image_ms:.2f}"; ds.CineRate = int(round(1000 / temps_image_ms))
    ds.PixelData = images.tobytes()
    ds.is_little_endian, ds.is_implicit_VR = True, False
    ds.save_as(chemin, enforce_file_format=True)

ids = sorted({os.path.basename(f)[7:11] for f in glob.glob(f"{SRC}/patient*_4CH_ED.nii.gz")})
cfg = {}
if os.path.exists(f"{SRC}/Info_4CH.cfg"):
    cfg = dict(l.split(": ", 1) for l in open(f"{SRC}/Info_4CH.cfg").read().splitlines() if ": " in l)
fichiers = []
for i, p in enumerate(ids):
    etude = dict(uid=generate_uid(), date=(datetime.date(2026, 12, 1) + datetime.timedelta(days=i)).strftime("%Y%m%d"))
    series = [("4CH_half_sequence", "4 cavites - film ED vers ES"), ("4CH_ED", "4 cavites - coeur plein (ED)"),
              ("4CH_ES", "4 cavites - coeur contracte (ES)"), ("2CH_ED", "2 cavites - coeur plein (ED)"),
              ("2CH_ES", "2 cavites - coeur contracte (ES)")]
    for n, (suffixe, desc) in enumerate(series, 1):
        src = f"{SRC}/patient{p}_{suffixe}.nii.gz"
        if not os.path.exists(src): continue
        images, esp = lire(src)
        fps = float(cfg.get("FrameRate", 50)) if p == "0060" else 50.0
        chemin = f"{OUT}/CAMUS-{p}_{n}_{suffixe}.dcm"
        ecrire(images, esp, p, etude, generate_uid(), n, desc, chemin, 1000 / fps)
        d = pydicom.dcmread(chemin); assert d.pixel_array.shape[-2:] == images.shape[1:]
        fichiers.append(chemin); print(os.path.basename(chemin), images.shape, f"{os.path.getsize(chemin) / 1e6:.1f} Mo")

zp = "/home/claude/out/CAMUS_3_patients_DICOM.zip"
with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
    for f in fichiers: z.write(f, os.path.basename(f))
    z.writestr("LISEZMOI.txt", "3 patients CAMUS convertis en DICOM (echographie cardiaque), anonymises.\n"
               "A glisser dans Orthanc Explorer 2 > Importer.\n\nCitation obligatoire de la base CAMUS :\n" + open(f"{SRC}/MANDATORY_CITATION.md").read())
print(zp, f"{os.path.getsize(zp) / 1e6:.1f} Mo")
