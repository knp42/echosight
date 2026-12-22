# EchoSight

**AI-based left ventricular ejection fraction (LVEF) from echocardiography, built to run offline and plug into a hospital PACS.**

![EchoSight interface](docs/interface.png)

EchoSight estimates the left ventricular ejection fraction from apical echocardiography views. It combines two deep learning approaches and is connected to an Orthanc PACS: every new exam is analysed automatically, and the result is written back into the patient record. Everything runs on a local Windows computer, without Internet.

It is designed for African health centres where echocardiograms are acquired but cardiologists are scarce.

> **Research prototype. Not a medical device.** Results must be reviewed by a qualified clinician.

*Formerly named CoeurScan; some file names still use that name.*

---

## Results

Evaluated on the **EchoNet-Dynamic test set** (Stanford, 1,277 videos never seen during training):

| Metric | Segmentation model (v6c) | Video model (v7) |
| --- | --- | --- |
| Mean absolute error on LVEF | 6.7 points | **4.1 points** |
| Median absolute error | 4.8 points | 3.2 points |
| Correlation with cardiologists (r) | 0.64 | 0.90 |
| AUC, reduced LVEF | 0.93 | 0.98 |
| Sensitivity / specificity | 91 % / 81 % | 88 % / 96 % |
| Dice (end-diastole / end-systole) | 0.92 / 0.90 | n/a |

On the **CAMUS test set**, the segmentation model reaches a Dice of 0.93 and an LVEF error of 5.1 points.

For the video model, 70 % of videos have an error below 5 points. Averaging the two models (4.8 points) does not beat the video model alone. The segmentation model is kept because its contours can be checked visually by a clinician.

## Example

A CAMUS test patient with a severely reduced ejection fraction (expert reference: about 7 to 12 %). EchoSight measures 13 % and raises an alert. The clip is only half a heartbeat long, so the video estimate (21 %) is shown as indicative only.

![EchoSight result for a patient with reduced ejection fraction](docs/result_example.png)

## How it works

### Two models

1. **v6c, segmentation.** An ensemble of 5 U-Nets (one per CAMUS cross-validation fold, fine-tuned with EchoNet-Dynamic tracings) segments the left ventricle at end-diastole and end-systole. It uses horizontal-flip test-time augmentation. Volumes come from the biplane Simpson method (20 discs), followed by a linear calibration on reference LVEF. A single-plane mode is used when only the 4-chamber view is available.
2. **v7, video.** An R(2+1)D-18 network, pretrained on Kinetics and fine-tuned on EchoNet-Dynamic. It reads 32 frames of the cine loop (sampling period 2) and regresses LVEF directly. At test time it averages predictions over the whole clip.

Both models are exported to ONNX and run with ONNX Runtime on CPU.

When a clip is too short for the video model (shorter than its input window, and padded back and forth), EchoSight reports the segmentation result and shows the video estimate as indicative only.

### PACS integration

```mermaid
flowchart LR
    A[Ultrasound machine] -- DICOM --> B[(Orthanc PACS)]
    B -- new stable study --> C[EchoSight connector<br/>Python, Windows service]
    C --> D[View & phase detection<br/>4CH / 2CH, ED / ES]
    D --> E[v6c segmentation<br/>+ v7 video model]
    E --> F[Result image + LVEF<br/>new DICOM series]
    F -- REST API --> B
    B --> G[Clinician: Orthanc viewer<br/>or EchoSight app]
```

`connecteur_coeurscan.py` does four things:

- It watches Orthanc's `/changes` feed. For each new study, it detects the apical views and cardiac phases from the DICOM descriptions.
- It runs both models and builds a result image showing the contours and the LVEF.
- It stores that image back in the patient's study as series 900, "EchoSight IA", using `/tools/create-dicom`, then labels the study as analysed.
- It serves the EchoSight web app at `http://localhost:8050`, with a proxy to Orthanc. Clinicians can open any study and re-run the analysis.

The connector can be installed as a Windows service (`INSTALLER_SERVICE.bat`): it starts with the computer, runs without a window, and restarts on failure. `CREER_ICONE_BUREAU.bat` creates a desktop icon that opens the app in its own window.

## Repository layout

| Path | Content |
| --- | --- |
| `CoeurScan_v6.html` | The EchoSight web app: one self-contained file, with ONNX Runtime Web embedded |
| `connecteur_coeurscan.py` | Orthanc connector, automatic analysis and local web server |
| `*.bat`, `*.ps1` | Windows installation, service, diagnostic and desktop-icon scripts |
| `notebooks/01_segmentation_v6c_CAMUS_EchoNet.ipynb` | Training and evaluation of the segmentation ensemble (Kaggle, GPU) |
| `notebooks/02_video_v7_EchoNet.ipynb` | Training and evaluation of the video model (Kaggle, GPU) |
| `notebooks/03_EchoNet_to_DICOM_for_testing.ipynb` | Converts EchoNet-Dynamic TEST videos to DICOM studies, to test the full PACS pipeline (outputs stay private) |
| `comparer_echonet.py`, `COMPARER_ECHONET.bat` | Compares EchoSight results stored in Orthanc with the Stanford reference LVEF |
| `tools/camus_vers_dicom.py` | Converts CAMUS NIfTI files to DICOM, to test the PACS pipeline |
| `modeles/`, `modeles_video/` | Where the ONNX weights go (not included, see below) |

## Data and weights

**No patient data and no model weights are included in this repository.**

- **CAMUS**: request access from the [CAMUS challenge](https://www.creatis.insa-lyon.fr/Challenge/camus/) organisers.
- **EchoNet-Dynamic**: request access through the [EchoNet-Dynamic page](https://echonet.github.io/dynamic/) under its research use agreement. Weights trained on it are for **non-commercial research use only**.
- To reproduce the results, run the two notebooks on Kaggle (GPU T4) after obtaining access. The notebooks read the access key from a Kaggle secret and never store it.

## Quick start (Windows)

1. Install [Orthanc](https://www.orthanc-server.com/) and Python (Miniconda).
2. Run `INSTALLER_une_seule_fois.bat`, which installs `numpy`, `scipy`, `onnxruntime` and `pillow`.
3. Put the five `unet_echo_v6_pli*.onnx` files in `modeles/`, and optionally `echo_fevg_video_v7.onnx` in `modeles_video/`.
4. Run `INSTALLER_SERVICE.bat` for automatic analysis, or `LANCER_CoeurScan.bat` to try it.
5. Run `CREER_ICONE_BUREAU.bat` and open EchoSight from the desktop.

## Limitations

- The models are trained on European (CAMUS) and North American (EchoNet-Dynamic) data. Performance on African patients and on other ultrasound machines has not been measured yet.
- CAMUS cine loops cover only half a cardiac cycle, which limits the video model on that data.
- This is a research tool. It has not been clinically validated and is not approved as a medical device.

## References

- Leclerc S. et al. *Deep Learning for Segmentation using an Open Large-Scale Dataset in 2D Echocardiography*. IEEE TMI, 2019 (CAMUS).
- Ouyang D. et al. *Video-based AI for beat-to-beat assessment of cardiac function*. Nature, 2020 (EchoNet-Dynamic).
- Tran D. et al. *A Closer Look at Spatiotemporal Convolutions for Action Recognition*. CVPR, 2018 (R(2+1)D).
- Ronneberger O. et al. *U-Net: Convolutional Networks for Biomedical Image Segmentation*. MICCAI, 2015.

## Author

**Paulareine Kenfack Nguimfack**, Cameroon. Clinical biochemist (MSc) working on deep learning for medical imaging.
GitHub: [knp42](https://github.com/knp42)

---

### En bref (français)

EchoSight mesure la fraction d'éjection du ventricule gauche sur échographie avec deux modèles d'IA : des contours par U-Net, et un modèle vidéo qui lit tout le film. Sur 1 277 vidéos de Stanford, l'erreur moyenne est de 4,1 points. EchoSight est relié au PACS Orthanc et fonctionne sans Internet. C'est un prototype de recherche, pas un dispositif médical. Aucune donnée de patient ni aucun poids de modèle n'est publié ici.
