# Stage D — Evaluation Report (Untouched Test Set)

## 1. Test Split & Model
- **Weights Evaluated:** `models/best.pt` (`6.22 MB`, YOLOv8n Epoch 16, optimizer stripped)
- **Test Set:** `datasets/signboard_damage_yolo/images/test` (`172` unique images, `177` instances: `86` `normal_signboard`, `91` `damaged_signboard`) — **never used during training or hyperparameter selection**.
- **Command:** `python scripts/evaluate.py --weights models/best.pt --data configs/dataset.yaml --split test --out-dir J:\margdarshak_runs\eval --name final_test`

## 2. Quantitative Metrics (Test Set)
| Scope | Images | Instances | Precision | Recall | F1 | mAP@50 | mAP@50:95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **All Classes** | 172 | 177 | **0.9533** | **0.8242** | **0.8841** | **0.9173** | **0.6514** |
| `normal_signboard` | 86 | 86 | 0.9821 | 0.8023 | 0.8832 | 0.8979 | 0.5715 |
| `damaged_signboard` | 86 | 91 | 0.9245 | 0.8462 | 0.8836 | 0.9368 | 0.7314 |

- **Inference Speed (RTX 3050 6GB):** `6.06 ms` preprocess + **`8.42 ms` inference** + `6.41 ms` postprocess (~`20.9 ms` total / ~`47.8 FPS`).
- **Confusion Matrix Plot Limitation:** Ultralytics reported `WARNING ConfusionMatrix plot failure: Unable to allocate 18.5 MiB` during plotting due to low system RAM/virtual memory, though all scalar metrics (`eval_test_metrics.json`) were computed and saved cleanly.

## 3. Qualitative Inference & Error Analysis (10 Unseen Test Samples)
Tested via `scripts/predict.py --weights models/best.pt --source J:\margdarshak_runs\sample_test_inputs --output-dir J:\margdarshak_runs\predict_test --conf 0.25`:
- `mts_1039_frame_880.png`: `normal_signboard` (`0.6774`)
- `mts_1039_frame_884.png`: `normal_signboard` (`0.7314`, `0.3190`)
- `mts_1039_frame_892.png`: `normal_signboard` (`0.7717`)
- `mts_111_frame_1256.png`: `normal_signboard` (`0.6179`)
- `mts_111_frame_737.png`: `normal_signboard` (`0.7062`)
- `rf_test_d0008.jpg` .. `rf_test_d0069.jpg`: all 5 predicted `damaged_signboard` (`0.4534`, `0.3522`, `0.5184`, `0.8850`, `0.8417`).

**Known Failure Modes & Limitations:**
1. **Small/Distant Sign Recall (`normal_signboard` R = `0.8023`, mAP50-95 = `0.5715`):** `missing_sign_dataset` dashcam frames contain smaller roadside signs than Roboflow close-up photos, leading to ~19.8% missed small/distant normal signs and looser IoU boxes.
2. **Domain Correlation Risk:** Because `damaged_signboard` comes from Roboflow (`640x640` letterboxed) and most `normal_signboard` comes from `missing_sign_dataset` (`960x540` dashcam), real-world Indian dashcam damaged signboards should be added in future iterations to ensure the classifier does not partially rely on framing/resolution cues.
