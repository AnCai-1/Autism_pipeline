# Three-gate study on the Windows lab computer

This is a reconstruction of the wearable study described in the manuscript. It keeps the original Pyannote predictions fixed. Two selectors are reported side by side. The first follows the paper and chooses the earliest speaker in the full recording. The second uses the existing CAM++ choice. Both are evaluated after enrollment. The three auxiliary systems use the earliest-speaker rule in both comparisons.

## Run from VS Code

Extract the supplied ZIP into the existing Autism_pipeline checkout. Open a PowerShell terminal in the repository root. The launcher looks for Python 3.11, the existing study interpreter under `%LOCALAPPDATA%\pyannote-gpu`, and these inputs.

| Folder | Required contents |
| --- | --- |
| `data` | Participant folders with the original `Audio` WAVs and `new_label` CSVs |
| `study_out_timeline_934da8a` | Original `decisions.json` and `cache-v1` with named turns and predictions |
| `study_out_selection` | Original `selection-cache` containing the CAM++ candidate statistics |

Retain the original uncoded local outputs. The public coded replay uses different file identifiers. If you use a different study environment, append `--study-python "C:\path\to\Scripts\python.exe"` to each command. The working study environment should already have pyannote.audio 4.0.4 and CUDA PyTorch 2.8.0. No new token file is needed.

### Run the whole study

```powershell
py -3.11 scripts/paper_study_windows.py --mode full
```

The launcher checks the inventory and the existing detector-only scores. It runs the shortest file through each model before starting the full run. It creates a separate `%LOCALAPPDATA%\paper-aux-311` environment with PyTorch CUDA 12.6, NeMo, Silero and ModelScope dependencies. The first run needs internet for packages and model weights. It does not install packages into the existing Pyannote environment. Close GPU-heavy applications if the RTX 2080 has little free memory. One model family runs at a time. Model inference can use CUDA while Silero VAD, clustering, audio I/O and summary statistics can use CPU.

If Community-1 requires authentication, accept the model conditions on Hugging Face and sign in on the lab computer. Keep the token local.

```powershell
& "$env:LOCALAPPDATA\pyannote-gpu\Scripts\hf.exe" auth login
```

Repeat the full command after interruption. Clip-level output is saved atomically under `study_out_paper/private`. Cache signatures bind the detector code, original audio fingerprint, enrollment boundary and prediction inputs. Use a fresh `--out` folder if changing model packages or weights. A model exception stops completion. Once the cause is resolved the same command reuses successful extractions. No automatic upload is performed.

### Optional shorter runs

| Command suffix | Purpose |
| --- | --- |
| `--mode verify` | Replay the existing gate and evaluate it under `study_out_paper/check`. No new inference. |
| `--mode smoke` | Run one recording through all four models. This is the default when mode is omitted. |
| `--mode native` | Run the two native Pyannote gates without installing the auxiliary packages. Outputs are partial. |
| `--mode full` | Run all three gates, screen and evaluate. Reuses the smoke and native caches in the same output directory. |

Native and full runs in the same output directory replace the summary tables and frozen screen, while retaining reusable model caches. Check `run.json` in the latest successful report for the model list. The output of a failed run is incomplete.

## Expected checks and files

The original baseline contains 221 recordings. The 220 rankable outputs reproduce the historical two-stage calibration. That comparator is fixed and includes PA6 in its original percentile distribution. The new experiment excludes PA6 and PA17 before feature extraction and calibration. It processes 217 cached WAVs. It includes the PA8 timing file pending inventory reconciliation. It cannot screen the rest of the 611-file study without further predictions.

With unchanged lab data there should be 181 scorable references. The launcher's baseline check expects 147 of these to pass the previous 0.77 cutoff. The 0.70 cutoff retained 133. The check uses the entire local historical calibration and verifies its fingerprint and the original 176 and 157 retained counts before excluding PA6. Later screening uses no timing annotations or spreadsheet accuracy values. Missing and invalid references are counted only at evaluation. The duplicate PA1 exports must agree to 0.1 second and the higher-precision marker export is used. Repeated prefixes are normalized and marker names checked.

Open `study_out_paper/comparison.csv`. For analysis in the cloud, share only `study_out_paper/aggregate_report.zip` if your data-sharing rules allow aggregate participant codes. It contains the following files.

| File | Contents |
| --- | --- |
| `comparison.csv` | Pooled retained counts across all files and the labeled subset, retained labeled hours, F1, duration accuracy, MAE, error per hour and failures caught or missed |
| `by_participant.csv` | Same measures for each participant |
| `coverage.csv` | Gate availability, alignment warnings and label reconciliation counts |
| `run.json` | Frozen decision digest, model settings and calibration provenance |

Keep the `private` directory local. It includes identifiers, model intervals, feature values, calibrations and decisions. To repeat evaluation after correcting a label, run the following without recomputing the gates.

```powershell
$py = "$env:LOCALAPPDATA\pyannote-gpu\Scripts\python.exe"
& $py scripts/run_paper_gates.py evaluate --data-root data --out study_out_paper
```

## Interpret the comparison

- `first` chooses the first observed speaker on the cached whole file. `cam` keeps the earlier CAM++ selection, including the rule for similar candidate scores. Both use the original Pyannote turns. A missing CAM++ cluster is withheld by the combined screen. The ungated row still scores an empty prediction when reference speech exists.
- `current_0.77` and `current_0.70` are the historical two-stage gate. Its second-stage risk must be strictly below the cutoff. It only applies to CAM++.
- `seg`, `sep` and `dis` report the individual gates. Standalone gates with no score withhold the file. `combined` takes the maximum of available gates and accepts on equality. At least one score is required. Thresholds are 0.25, 0.50, 0.75, 0.80, 0.90 and 0.95.
- Compare `combined_keep_80` with `current_keep_80` for matched overall coverage, and likewise for 90%, 70%, 60% and 50%. The audio cohort sets each target, so the number with labels can differ. The current ranking orders stage-one failures last and otherwise sorts by stage two. Maximum-risk ties are resolved by a stable hash of the recording key. The fixed-cutoff rows never break ties.
- Duration accuracy is 100 times the smaller speaking total divided by the larger. Temporal F1 is twice the overlapping target time divided by the sum of target times. For both, the reference is exclusively `new_label`. Both timelines are clipped after the cached opening. Error rate is 60 times absolute error in seconds divided by naturalistic recording length in seconds. Means give every file equal weight. Below 80% duration accuracy and F1 below 0.80 are separate outcomes.

## Implementation choices to verify with the authors

1. Pyannote Community-1 is rerun because the previous cache lacks posteriors and centroid vectors. The pinned revision is unchanged. We extract soft local speaker probabilities from powerset log probabilities before the conversion to hard masks. For each frame we take the maximum local marginal and average overlapping windows. This measures activity support inside target turns. It does not estimate identity confidence or missed speech. The paper omits this reduction detail. Table II uses higher support as higher risk and reverses low-support fractions and entropy. This differs from the earlier informal description. We use frame-level q10 and q25, thresholds 0.50 and 0.70 and binary entropy in nats (mean and q90).
2. The separation gate uses native Pyannote centroids and cosine distance on their original dimensions. The nearest distance is repeated as the centroid margin. Other terms are mean distance and maximum similarity. A unique best post-opening timeline IoU above 0.50 links rerun centroids to the cached target. Poor alignment, zero vectors, and no competitor can leave this gate undefined. Alignment is an implementation safeguard, tracked in coverage.csv.
3. Auxiliary choices are four-speaker streaming Sortformer v2.1 with one state for each file, Silero VAD with TitaNet-Large and average-linkage cosine clustering, and ModelScope's CAM++ segmentation-clustering pipeline. The manuscript does not specify the exact checkpoints or postprocessing. We use Sortformer probability 0.70, 0.1 s minimum speech and gap smoothing, 60 s frontend blocks, TitaNet windows up to 1.5 s and a cosine distance cutoff of 0.65. The cutoff is an engineering choice for this reconstruction. These settings have not been selected using human outcomes.
4. Each auxiliary selects its earliest speaker before clipping. A successful empty timeline counts as a model vote. A missing cache never silently becomes an empty timeline. Consensus requires at least half the available models, rounded up. Two empty timelines have IoU 1. The five terms are Pyannote duration deviation from the median, population standard deviation, mean Pyannote-to-auxiliary IoU, Pyannote seconds outside consensus and Pyannote-to-consensus IoU. Lower IoU increases risk.
5. The original 70 development files, split and percentile constants were unavailable. By default the new gate calibrates each selector on the other participants' automatic features, excluding the person being scored. The comparison remains exploratory because the overall study informed method choices. It does not recreate the original paper's 70/115 split. Individual component values are clipped to [0,1] after q10/q90 normalization with epsilon 1e-8, then averaged within each available gate. A constant calibration term contributes zero for a matching value.
6. To use compatible author percentiles, add `--calibration path\to\bounds.json` to the full command. Top-level keys are `first` and optionally `cam`. Each maps all 17 component names listed in `DIRECTIONS` in `src/ams/benchmark/paper_gates.py` to numeric `[q10, q90]` pairs. An omitted selector keeps participant-held-out calibration. Check that support, entropy, consensus, units and models match before applying external constants. The file must contain no labels.
