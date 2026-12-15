# Audio MAIN Speaker Benchmark

This project benchmarks diarization, speech segmentation, and speaker embedding
pipelines for finding the MAIN speaker timeline in conversational audio.

For benchmark evaluation, each recording has:

- a WAV file containing the conversation audio
- a reference timeline file marking the target/main speaker

For inference on audio alone, see [Run Without Ground Truth](#run-without-ground-truth).

The benchmark compares end-to-end diarization pipelines and segmentation +
speaker-embedding combinations using DER-style MAIN-speaker error, F1, recall,
precision, IoU, miss/false-alarm rates, and speaking-time error. It writes both
CSV tables and PNG heatmaps so results can be audited and understood quickly.

## What Is In This Repo

```text
.
├── src/ams/                         # Installable Python package
│   ├── benchmark/                   # Benchmark adapters, metrics, timelines
│   ├── config/                      # Presets for the older staged AMS pipeline
│   ├── dsp/                         # DSP helpers
│   ├── io/                          # Audio and serialization helpers
│   ├── ml/                          # Internal embedding helpers
│   └── stages/                      # Staged MAIN-speaker pipeline
├── scripts/                         # Isolated subprocess runners
├── tests/                           # Unit tests
├── orchestrate_benchmark.py         # One-recording 39-row benchmark runner
├── multi_recording_benchmark.py     # Folder/manifest multi-recording runner
├── threshold_sweep.py               # Dev/test threshold sweep runner
├── plot_benchmark_heatmaps.py       # Heatmap generation helper
├── run_wav_rttm_eval.py             # WAV + RTTM evaluation helper
├── pyproject.toml                   # Package metadata and dependencies
└── .gitignore                       # Keeps data, outputs, caches, secrets out
```

## What Is Not In This Repo

Do not commit private data, generated outputs, model caches, or secrets.

The `.gitignore` excludes:

- audio files: `*.wav`, `*.flac`, `*.mp3`, `*.m4a`
- reference/output tables: `*.csv`, `*.rttm`, spreadsheets, parquet, jsonl
- benchmark output folders: `benchmark_*`, `results*`, `outputs*`
- generated PNG heatmaps and timeline plots
- Python caches and virtual environments
- downloaded model/checkpoint files
- `.env` and token files

If you need to share data, use a private data store, a separate private repo, or
an institutional storage location. Keep this repository code-only.

## System Requirements

Recommended:

- Windows 10/11, Linux, or macOS
- Python 3.10 to 3.12
- Git
- FFmpeg available on `PATH`
- Enough disk space for model downloads and benchmark outputs
- CPU is sufficient for the built-in smoke test and the microphone comparison.
  The benchmark's local Pyannote and NeMo diarization adapters require CUDA.

Install FFmpeg:

- Windows: install from <https://ffmpeg.org/download.html> or use `winget install Gyan.FFmpeg`
- macOS: `brew install ffmpeg`
- Linux: `sudo apt-get install ffmpeg`

Check:

```powershell
ffmpeg -version
python --version
```

## Setup From Scratch

Clone the repository:

```powershell
git clone https://github.com/yzfn3/Autism_pipeline.git
cd Autism_pipeline
```

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

On macOS/Linux, activate with `source .venv/bin/activate` instead.

Install the core package and plotting dependencies:

```powershell
python -m pip install -e ".[viz]"
python -m unittest discover -s tests
```

For the optional model adapters, install the benchmark extra in an environment
with a compatible PyTorch build. NeMo and FunASR are separate dependencies;
install them only for the adapters you intend to run. The full model list is not
needed for the smoke test.

```powershell
python -m pip install -e ".[viz,benchmark]"
```

## Quick CPU Smoke Test

Use any short WAV and a reference CSV with `start_sec,end_sec` columns on the
same zero-based audio timebase. The intervals should mark the target speaker,
not all speakers. This command uses built-in baselines and downloads no models:

```powershell
python orchestrate_benchmark.py `
  --wav "C:\path\to\recording.wav" `
  --ref "C:\path\to\target.csv" `
  --out outputs/smoke `
  --diarization-pipelines none `
  --segmenters energy_vad_internal `
  --embeddings band_energy_internal
```

Check `outputs/smoke/RESULTS.md` and `outputs/smoke/all_results.csv`. The
orchestrated benchmark uses labeled reference intervals to enroll the target;
its scores are not a standalone identification test on unlabeled recordings.

## Credentials

Pyannote and some Hugging Face-hosted models require a Hugging Face token.

Create a token at <https://huggingface.co/settings/tokens>, accept any required
model licenses on Hugging Face, then set the token in your terminal:

```powershell
$env:HF_TOKEN = "hf_your_token_here"
```

Never commit tokens. Do not put real tokens in README examples, source code, or
tracked config files.

## Run Without Ground Truth

You do not need an annotation CSV to estimate a target-speaker timeline.
Reference labels are needed to calculate accuracy metrics such as precision,
recall, and F1. The benchmark commands below require a reference; use one of
these inference commands instead.

### One Recording

After installing the core package, run the older staged AMS pipeline:

```powershell
ams all --input "C:\path\to\recording.wav" --out outputs/unlabeled_recording
```

The default pipeline builds a voice profile from detected speech in the first
30 seconds, so the wearer should be the only speaker during that period. This
is enrollment audio, not a human annotation. Read the estimated speech
intervals in `outputs/unlabeled_recording/final_main_timeline.csv`.
Use a separate output directory for each recording. The output is an estimate,
not an accuracy score, and can include the enrollment speech itself.

### Aligned Piezo and Phone Recordings

After installing the Pyannote extra and setting up model access as described
[below](#compare-two-microphones), run the comparison without `--reference`:

```powershell
python scripts/compare_microphones.py `
  --piezo "C:\path\to\aligned_piezo.wav" `
  --phone "C:\path\to\aligned_phone.wav" `
  --out outputs/unlabeled_pair `
  --device auto
```

`comparison.json` contains the estimated speaker timelines. `comparison.csv`
reports the selected clusters and their estimated speech durations. Accuracy
fields are blank. The paired match uses the piezo's longest-duration cluster
as the target cue; agreement between microphones is not accuracy.

### Run the participant study on a Windows GPU

From the repository folder on the lab computer, use PowerShell and Python 3.11.
The setup checks CUDA by allocating a tensor. The first run downloads pyannote
Community-1 from Hugging Face and CAM++ from ModelScope. The Hugging Face
account must have accepted the Community-1 access terms.

```powershell
$gpuEnv = Join-Path $env:LOCALAPPDATA "pyannote-gpu"
if (!(Test-Path "$gpuEnv\Scripts\python.exe")) { py -3.11 -m venv $gpuEnv }
$py = Join-Path $gpuEnv "Scripts\python.exe"
& $py scripts/setup_study_gpu.py
& "$gpuEnv\Scripts\hf.exe" auth login
```

Set the root to the locally synced study folder containing the participant
directories. Choose an output folder on the lab disk and keep the same path
when resuming. The inventory counts only source WAVs directly inside
`PA<number>/Audio`. For the supplied study inventory this gives 221 recordings
across 18 participants. Seven additional WAVs are processed PA10 copies.

```powershell
$data = 'D:\StudyData'
$out = 'D:\StudyResults\gating'
& $py scripts/run_study_gating.py inventory --data-root "$data"
& $py scripts/run_study_gating.py run --data-root "$data" --out "$out"
& $py scripts/run_study_gating.py evaluate --data-root "$data" --out "$out"
```

The run uses Community-1 on CUDA at batch size 1, WebRTC VAD, CAM++ cluster
selection, and an auxiliary Resemblyzer target timeline. Enrollment uses
the identical waveform opening across a participant's recordings. The target
duration includes the opening. Gate features measure the natural conversation
after that opening. For unprefixed recordings with a known target-only
enrollment WAV, put it in a separate folder under the participant ID
(e.g. `PA2.wav`) and add `--enrollments "D:\Enrollment"` to `run`.
An enrolled participant with this override uses the entire recording as natural
conversation. Participants without an override still use their shared opening.

The runner calculates the three risk distributions locally from the first
11 PA1 and 10 PA3 recordings in filename order, using audio alone. This
repeats the pilot calibration on the lab predictions. All participants then
share one ranking. The retention budgets keep the lowest-risk 90%, 80%, or
60% of recordings with all three measurements, rounded up. Enrollment
failures, unavailable target clusters, and incomplete gate scores appear
with their status and receive neither retention flag. Rerunning the same
command reuses completed diarization and predictions for matching audio and
enrollment. The lab implementation uses the pilot's WebRTC support,
plausible-cluster duration gap, and auxiliary-model duration gap. Reproducing
the teammate's different maximum-risk cutoff would require their additional
model outputs and frozen normalization parameters.

`recordings.csv` lists participant, predicted target seconds, gate
measurements, rank, and retention flags. `decisions.json` contains the frozen
decisions and full target intervals. The optional evaluation reads timing
CSVs only from each participant's `new_label` folder and records missing,
ambiguous, or unsupported references in `evaluated_recordings.csv`.
`comparison.csv` compares ungated, 90%, 80%, and 60% retention for the pooled
study and for each participant using mean F1, speaking-time MAE (seconds),
and duration accuracy (100 times the shorter duration divided by the longer
duration). `accuracy_screening.csv` counts low-accuracy recordings caught or
missed and how many flagged recordings meet the accuracy floor or lack a
usable score. Change the evaluation threshold with `--accuracy-floor 85`.

The runner supports two additional audio-only rankings with `--gate-ranking`
on `run`. Both compare the models' target-speaker estimates after the
enrollment opening.

- `relative-disagreement` divides the difference in total speaking times
  by the larger estimate.
- `timeline-disagreement` subtracts the shared speaking time divided by the
  larger estimate from 1. It can flag recordings where the models report
  similar totals but assign the target to different intervals.

These options work without a PA1/PA3 calibration set. Missing estimates and
pairs of zero estimates are flagged for review. The retention percentages
apply to recordings with usable rankings, so those automatic flags can
increase the overall review share. When rerunning in the same output folder,
the runner can reuse existing speaker predictions and regenerate the
auxiliary timeline to add missing scores to older cached files. The CSVs
and decisions in that output folder reflect the most recent run.

### Compare four target-speaker selection rules

Use the existing Windows study environment and a completed shared-opening
study folder containing `cache-v1`. The comparison verifies each WAV hash
and reuses the saved Pyannote speaker turns, WebRTC VAD and enrollment source.
It recomputes CAM++ similarities once for the four rules. A separate output
folder preserves the earlier results. No new Pyannote inference is needed.

From the repository root in VS Code PowerShell, use the paths from your run.

```powershell
$py = ".\.venv-study-gpu\Scripts\python.exe"
$baseline = ".\study_out_timeline_934da8a"
$out = ".\study_out_selection"
& $py scripts/compare_study_selection.py run --data-root data --baseline $baseline --out $out --pilot PA1 PA3 PA6 PA9
if ($LASTEXITCODE -ne 0) { throw "Selection run failed. Check the last error before evaluating." }
& $py scripts/compare_study_selection.py evaluate --data-root data --out $out --pilot-prefer-exact
if ($LASTEXITCODE -ne 0) { throw "Evaluation failed." }
Import-Csv "$out\comparison.csv" | Where-Object { $_.participant -eq "All" } | Format-Table cohort, selection, method, retained, timing_labels_scored, mean_f1, mean_abs_speaking_time_error_sec, mean_duration_accuracy_pct, below_floor_caught, below_floor_total
```

If CAM++ is already available offline, pass `--cam-model` with the full path
to its ModelScope model directory on `run`. Rerunning the same command resumes
from completed recordings in `selection-cache`. Use a new output directory
if you replace the model weights in place.

All rules use the same candidates, each with at least three clean 1.5-second
clips. The score uses speech after the shared opening.

| Selection | How the winning cluster is chosen |
| --- | --- |
| `current` | Most speaking time among clusters within 0.10 of the best centroid cosine |
| `max_cosine` | Highest centroid cosine to enrollment |
| `weighted` | Highest cosine plus 0.10 times the cluster's share of all eligible speaking seconds |
| `matched_seconds` | Most seconds in turns of at least 0.5 s with a CAM++ cosine of at least 0.31 to enrollment |

The weight and minimum turn length are experimental choices. The 0.31
threshold comes from the CAM++ model configuration. Ties in the alternatives
use higher centroid cosine, then longer speech, then speaker ID. The winning
cluster contributes all its post-opening turns to the prediction. Evaluation
also includes the opening.

Each method ranks timeline disagreement independently. Existing disagreement
scores are reused when all four methods select the cached speaker. Otherwise
one auxiliary timeline is shared across methods for that recording. The
optional `--pilot` group gets its own ranking in addition to the full cohort.
Both use 90%, 80% and 60% retention targets.

Only `evaluate` reads `new_label`. The full cohort skips ambiguous matches.
For the pilot, `--pilot-prefer-exact` resolves duplicate exports when one CSV
stem exactly matches the WAV stem, ignoring case. Omit the flag for the
standard policy in both cohorts. The default low-accuracy floor is 80%.

Use `comparison.csv` for pooled and per-participant performance and failure
counts. Use `evaluated_recordings.csv` for individual results. Inspect
`selections.csv` for changes from the cached baseline and `candidates.csv` for
the underlying scores. Each cohort and method also has its own decisions
and screening tables. Keep these study outputs private.

### Verify individual segments with CAM++ on the Windows GPU

Use the lab computer's existing Python environment, the original WAVs and
the completed timeline-disagreement study. The baseline folder must contain
both `decisions.json` and `cache-v1`. The experiment reads the original
Pyannote turns, WebRTC VAD, enrollment source and target selection. It keeps
the original 90%, 80% and 60% retention masks identical for all four variants.

From the repository root in VS Code PowerShell, update the paths if needed.
A separate output folder keeps previous study runs intact.

```powershell
$py = ".\.venv-study-gpu\Scripts\python.exe"
$script = "scripts/compare_study_segments.py"
$base = ".\study_out_timeline_934da8a"
$out = ".\study_out_segments"
& $py -m pip install "openpyxl>=3.1,<4"
if ($LASTEXITCODE) { throw "Excel dependency installation failed" }
& $py $script check --data-root data --baseline $base
if ($LASTEXITCODE) { throw "Check the baseline and WAV inventory" }
& $py $script run --data-root data --baseline $base --out $out
if ($LASTEXITCODE) { throw "Resume run after resolving the error" }
& $py $script evaluate --data-root data --out $out
if ($LASTEXITCODE) { throw "Check evaluation references" }
Import-Csv "$out\comparison.csv" | Where-Object { $_.participant -eq "All" } |
    Format-Table variant, setting, retained, duration_scored, mean_duration_accuracy_pct, mae_seconds, timing_scored, mean_f1, below_80_retained, fixed_retained, new_failures_retained
```

`check` verifies WAV hashes, shared enrollment, cached target times and
original gate decisions before any GPU work. `run` repeats the checks, then
loads CAM++ on CUDA as needed. To use local weights, pass `--cam-model`
with the CAM++ model directory on `run`. Pyannote and the auxiliary model
are never rerun. Completed recordings resume from `window-cache`. Use a
fresh output folder if replacing the model weights at the same path.

| Variant | Change to the original timeline |
| --- | --- |
| `baseline` | Keep the original target timeline |
| `recovery` | Add non-target windows with enrollment cosine ≥0.41 |
| `removal` | Remove target windows with enrollment cosine ≤0.21 |
| `combined` | Apply both edits to the baseline |

The shared opening stays unchanged and contributes to evaluation. After
the opening, only single-speaker spans of at least 1.5 seconds qualify.
All clusters are considered, including small clusters that were ineligible
for the initial target selection. Longer spans are split evenly into windows
of at most 5 seconds. WebRTC speech must cover at least 80% of each window.
Short, overlapping, weakly supported and uncertain portions keep their original
assignment. If no target was selected, recovery can still add speech, and
the original unranked recording remains flagged. Each eligible window is
embedded once. The experimental cutoffs leave a margin of 0.10 on either
side of 0.31. The options `--recover-at` and `--remove-at` on `run` reuse
cached scores. Preserve the initial comparison and evaluate any tuned
settings on separate participants.

Only `evaluate` reads references, after `segment_decisions.json` is saved.
It matches the recording ID in column B and the `new labelling` seconds
on each `comparison` sheet in `PA<number>_comparison.xlsx`. For PA7 use
`PA7_comparison_2.xlsx`. Pass `--reference-root` to `evaluate` if the
workbooks are stored outside `data`. Duration accuracy is 100 times the
shorter duration divided by the longer. MAE uses the same workbook totals.
F1 uses unambiguous `new_label` timing CSVs independently. The original
study has 221 recordings, 220 duration references and 179 timing scores.
Check both counts before comparing runs.

Read `comparison.csv` for pooled and participant summaries. Compare ungated
variants first, then compare matched retained sets. A failure has duration
accuracy below 80%. Fixed and new failures count transitions across 80% in
the retained set relative to baseline. Flags and captured failures use the
original gate decisions and each variant's own errors. Keep the individual
`evaluated_recordings.csv`, cached scores and timelines private.

### Reliability Gates

`ams gate` checks an estimated target-speaker timeline from audio-only model
outputs and records an accept or review decision. It measures the following
signals:

- Segmentation support is the fraction of the primary target timeline covered
  by an independent VAD.
- Speaker separation is the selected cluster's enrollment similarity minus
  the highest similarity among the other clusters.
- Cross-model disagreement is one minus the temporal intersection-over-union
  of the two target-speaker timelines.

This implementation uses empirical risk percentiles and a cutoff calibrated
on unlabelled recordings.

Give `ams gate measure` a JSON list with one object per recording. Paths are
relative to the manifest. Use `start_sec,end_sec` timeline CSVs in elapsed
seconds on the same WAV timebase. The `primary` timeline can be the
`final_main_timeline.csv` produced by `ams all`. Generate `vad` with a separate
speech detector and `secondary` with a separate target-speaker model. Use the
same target for both models and provide comparable cosine scores for the
candidate speaker clusters when available.

```json
[
  {
    "recording_id": "recording_01",
    "duration_sec": 120.0,
    "primary": "recording_01/final_main_timeline.csv",
    "vad": "recording_01/independent_vad.csv",
    "secondary": "recording_01/secondary_main.csv",
    "selected_speaker": "SPEAKER_00",
    "speaker_scores": {"SPEAKER_00": 0.81, "SPEAKER_01": 0.73}
  }
]
```

```sh
ams gate measure development.json --out development_signals.json
ams gate calibrate development_signals.json --review-fraction 0.10 --out gate_config.json
ams gate measure test.json --out test_signals.json
ams gate apply test_signals.json --calibration gate_config.json --out decisions.json
ams gate evaluate decisions.json references.json --out evaluation.json
```

Development and test manifests list separate recordings. Calibration uses the
maximum of the three available risk percentiles and sets a cutoff for the
requested development review fraction. The applied review fraction can vary
with ties, missing signals, and the distribution of the evaluation recordings.
A missing primary speech estimate, VAD, or comparison timeline sends a recording
to review. If the speaker margin is unavailable, the available timeline signals
determine the risk and the decision records that the margin was unavailable.
A header-only comparison CSV represents a successful empty prediction. Omit
the corresponding path after a model failure so that the signal is unavailable.

Create `references.json` for the evaluation step as an object mapping each
recording ID to its reference CSV, for example
`{"recording_01": "new_label/recording_01.csv"}`. The evaluation reads the saved
decisions and reports retention, F1, and speaking-time MAE for all scored
recordings and for the accepted and review groups.

## Compare Two Microphones

The paired comparison uses Pyannote Community-1. Install the narrow extra,
accept the [model terms](https://huggingface.co/pyannote/speaker-diarization-community-1),
and set `HF_TOKEN` as above. The first run needs the model weights; a cached
model can be used with `HF_HUB_OFFLINE=1`.

```powershell
python -m pip install -e ".[viz,pyannote]"
python scripts/compare_microphones.py `
  --piezo "C:\path\to\aligned_piezo.wav" `
  --phone "C:\path\to\aligned_phone.wav" `
  --reference "C:\path\to\target.csv" `
  --out outputs/microphone_pair `
  --device auto
```

Inputs must already be time-aligned and have identical sample rates and frame
counts. Equal lengths alone do not establish alignment. Omit `--reference` for
an unlabeled pair; accuracy fields will be blank. The output directory must be
new. `comparison.json` includes all anonymous clusters and inference timings;
`comparison.csv` compares each microphone's longest cluster and the phone
cluster with the greatest temporal overlap with the piezo anchor, measured by
Dice. Paired matching uses both recordings and assumes the piezo's longest
cluster is the wearer. It does not validate standalone phone identification.

To plot supplied precision and recall as percentages with calculated F1:

```powershell
python scripts/plot_microphone_metrics.py `
  --piezo 90 85 --phone 80 75 `
  --title "Example comparison" --hypothetical `
  --out outputs/example_microphone_scores.png
```

The example values are illustrative. Keep `--hypothetical` for simulated scores;
omit it only when plotting observed results. The repository does not include
private recordings, labels, or past study results.

## Data Layout

The multi-recording runner accepts one folder containing mixed WAV and CSV files.
It pairs files by normalized stem:

```text
data/
├── session_01.wav
├── VAD_session_01.wav.csv
├── session_02.wav
└── VAD_session_02.wav.csv
```

Supported CSV references include simple `start_sec,end_sec` rows and the
project's VAD/timeline CSV formats. RTTM references are supported by the
single-recording runner for standardized diarization datasets.

Before running models, check pairing:

```powershell
$env:PYTHONPATH = "src"
python multi_recording_benchmark.py `
  --input-dir "C:\path\to\wav_csv_folder" `
  --out benchmark_manifest_discovery `
  --discover-only
```

Review:

- `benchmark_manifest_discovery/discovered_manifest.csv`
- `benchmark_manifest_discovery/pairing_report.csv`

## Model Sets

Default end-to-end diarization pipelines:

- `nemo_sortformer`
- `pyannote_community_1`
- `silero_campp_clustering`

Default segmentation models:

- `nemo_sortformer`
- `pyannote_community_1`
- `silero_campp_clustering`
- `silero_vad`
- `webrtc_vad`
- `energy_vad_internal`

Default speaker embedding models:

- `titanet`
- `ecapa_tdnn`
- `wavlm`
- `campp`
- `speechbrain_resnet`
- `resemblyzer_dvector`

The default full benchmark produces:

- 3 native/end-to-end diarization rows
- 6 segmentation models x 6 embedding models = 36 rows
- 39 rows per recording


## Run One Recording

```powershell
$env:PYTHONPATH = "src"
$env:HF_TOKEN = "hf_your_token_here"

python orchestrate_benchmark.py `
  --wav "C:\path\to\recording.wav" `
  --ref "C:\path\to\reference.csv" `
  --out benchmark_one_recording `
  --enrollment-strategy spread `
  --skip-existing
```

Important flags:

- `--skip-existing` reuses completed artifacts and row CSVs
- `--enrollment-strategy spread` samples enrollment audio across the reference
- `--threshold` sets the speaker verification threshold, default `0.62`
- `--window-sec` and `--hop-sec` control sliding classification windows
- `--collar-sec` applies evaluation collar, default `0.0`

Outputs:

- `RESULTS.md`
- `all_results.csv`
- `diarization_pipelines.csv`
- `segmentation_embedding_matrix.csv`
- `heatmaps/*.png`
- `timelines/*.main.csv`
- `logs/*.log`
- `artifacts/*.json`

## Run A Multi-Recording Benchmark

```powershell
$env:PYTHONPATH = "src"
$env:HF_TOKEN = "hf_your_token_here"
$env:AMS_EMBED_BATCH_SIZE = "16"

python multi_recording_benchmark.py `
  --input-dir "C:\path\to\wav_csv_folder" `
  --out benchmark_full_study `
  --sort-by-duration `
  --skip-existing `
  --plot-limit 2000 `
  --enrollment-strategy spread
```

Use `--sort-by-duration` so shorter files finish first and you get useful
partial results quickly.

Use `--skip-existing` every time you resume. It prevents rerunning recordings
that already have `all_results.csv`, and it passes resume behavior down to the
single-recording orchestrator.

The runner updates partial aggregate outputs after each completed recording:

- `MULTI_RESULTS_PARTIAL.md`
- `recording_run_status.csv`
- `all_recording_results.csv`
- `aggregate_by_model.csv`
- `aggregate_heatmaps/*.png`

Final outputs:

- `MULTI_RESULTS.md`
- `multi_manifest.json`
- `discovered_manifest.csv`
- `pairing_report.csv`
- `recording_run_status.csv`
- `all_recording_results.csv`
- `aggregate_by_model.csv`
- `aggregate_heatmaps/*.png`
- `timeline_plots/*.png`
- `recordings/<recording_id>/...`

## Heatmaps

Aggregate study-level heatmaps are written to:

```text
benchmark_full_study/aggregate_heatmaps/
```

The most useful files are:

- `aggregate_heatmap_der_mean.png`: lower is better
- `aggregate_heatmap_f1_mean.png`: higher is better
- `aggregate_heatmap_recall_mean.png`: higher is better
- `aggregate_heatmap_precision_mean.png`: higher is better
- `aggregate_heatmap_abs_speaking_time_error_sec_mean.png`: lower is better

Each recording also has per-recording heatmaps under:

```text
benchmark_full_study/recordings/<recording_id>/heatmaps/
```

## Resume A Long Run

If a long run stops, rerun the same command with the same output folder and
`--skip-existing`:

```powershell
python multi_recording_benchmark.py `
  --input-dir "C:\path\to\wav_csv_folder" `
  --out benchmark_full_study `
  --sort-by-duration `
  --skip-existing `
  --plot-limit 2000 `
  --enrollment-strategy spread
```

Resume behavior:

- completed recordings with `all_results.csv` are skipped
- existing segmenter artifacts are reused
- completed embedding row CSVs are reused
- missing rows continue from the incomplete point where possible

## Run In The Background On Windows

You can create a small PowerShell launcher like:

```powershell
$ErrorActionPreference = 'Continue'
Set-Location 'C:\path\to\repo'
$env:PYTHONPATH='src'
$env:HF_TOKEN='hf_your_token_here'
$env:AMS_EMBED_BATCH_SIZE='16'
Remove-Item Env:HTTP_PROXY -ErrorAction SilentlyContinue
Remove-Item Env:HTTPS_PROXY -ErrorAction SilentlyContinue
Remove-Item Env:http_proxy -ErrorAction SilentlyContinue
Remove-Item Env:https_proxy -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force benchmark_full_study | Out-Null
python multi_recording_benchmark.py --input-dir "C:\path\to\wav_csv_folder" --out benchmark_full_study --sort-by-duration --skip-existing --plot-limit 2000 --enrollment-strategy spread *> benchmark_full_study\background_run.log
```

Start it:

```powershell
Start-Process -FilePath powershell.exe `
  -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','C:\path\to\repo\run_full39_background.ps1') `
  -WindowStyle Hidden
```

Check running processes:

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -like '*benchmark_full_study*' } |
  Select-Object ProcessId,Name,CommandLine |
  Format-List
```

## Threshold Sweep

Use the threshold sweep to tune thresholds/windows on a random dev split and
test on a held-out split:

```powershell
$env:PYTHONPATH = "src"

python threshold_sweep.py `
  --input-dir "C:\path\to\wav_csv_folder" `
  --out benchmark_threshold_sweep `
  --dev-n 5 `
  --test-n 5 `
  --thresholds "0.45,0.55,0.62,0.70" `
  --window-hops "1.0:0.5,1.5:0.75,2.0:1.0" `
  --enrollment-strategies "first,longest,spread"
```

This is useful for pipeline development, but for a publishable study you should
avoid repeatedly tuning on the same evaluation cohort.

## Metrics

The benchmark reports:

- `precision`
- `recall`
- `f1`
- `iou`
- `der`
- `miss_rate`
- `false_alarm_rate_vs_ref`
- `speaking_time_error_sec`
- `speaking_time_error_pct_ref`
- `abs_speaking_time_error_sec`
- `abs_speaking_time_error_pct_ref`
- `wall_time_sec`

For aggregate results, `aggregate_by_model.csv` includes mean, median, and
bootstrap 95% confidence intervals for key metrics.

## Reproducibility Notes

For a study, record:

- repository commit hash
- Python version
- OS and hardware
- GPU/CPU details
- exact model list
- model checkpoint versions
- threshold/window/hop/enrollment parameters
- whether HF model licenses were accepted
- exact train/dev/test split if threshold tuning was used

Recommended command to capture commit:

```powershell
git rev-parse HEAD
```

Recommended command to run tests:

```powershell
python -m unittest discover -s tests
```

## Common Issues

### Hugging Face authentication

If Pyannote fails with access errors, set `HF_TOKEN` and accept the model terms
on Hugging Face.

### FFmpeg not found

Install FFmpeg and confirm `ffmpeg -version` works in the same terminal.

### Windows import/library issues

Some audio ML packages have Windows-specific native dependency issues. Check the
per-model logs under `recordings/<recording_id>/logs/`. Failed models are kept
in result tables as `not_available` rather than replaced by proxy scores.

### Long runtime

Full 39-pipeline studies are expensive. Use:

- `--sort-by-duration`
- `--skip-existing`
- `AMS_EMBED_BATCH_SIZE=16`
- a small smoke run first

Smoke run example:

```powershell
python multi_recording_benchmark.py `
  --input-dir "C:\path\to\wav_csv_folder" `
  --out benchmark_smoke `
  --sort-by-duration `
  --max-recordings 3 `
  --diarization-pipelines none `
  --segmenters energy_vad_internal,webrtc_vad `
  --embeddings resemblyzer_dvector `
  --skip-existing
```

## Development

Run tests:

```powershell
python -m unittest discover -s tests
```

Compile-check changed files:

```powershell
python -m py_compile orchestrate_benchmark.py multi_recording_benchmark.py
```

Before committing:

```powershell
git status --short
git status --ignored --short
```

Make sure data, generated benchmark folders, caches, tokens, and model files are
not staged.

## Citation / Study Use

This repository is a benchmarking and analysis scaffold. If you use it in a
study, cite the upstream model/tool authors as appropriate, including Pyannote,
NVIDIA NeMo, SpeechBrain, Microsoft WavLM, Silero VAD, WebRTC VAD, FunASR/CAM++,
Resemblyzer, and any standardized datasets used for validation.
